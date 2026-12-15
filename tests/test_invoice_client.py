"""Testes unitários para o cliente de busca automática de faturas no backend."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from src import credit_card, invoice_client, reconciler


def _mock_response(status_code: int = 200, json_data=None, text: str = ""):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data if json_data is not None else {}
    resp.text = text
    return resp


def test_fetch_latest_xp_invoice_integrates_with_credit_card_pipeline():
    xp_csv = (
        "Data;Estabelecimento;Portador;Valor;Parcela\n"
        "10/11/2026;SUPERMERCADO TESTE;TITULAR;R$ 120,50;-\n"
        "11/11/2026;Pagamentos Validos Normais;TITULAR;R$ -100,00;-\n"
    )
    resp = _mock_response(
        200,
        json_data={
            "bank": "xp",
            "source": "google_drive",
            "filename": "xp_2026_11.csv",
            "date": "2026-11-23T22:00:00Z",
            "csv_content": xp_csv,
        },
    )

    with patch("src.invoice_client.requests.get", return_value=resp) as mock_get:
        remote = invoice_client.fetch_latest_invoice("xp", api_url="http://backend.local:7555")

    mock_get.assert_called_once_with("http://backend.local:7555/invoices/xp/latest", timeout=30)
    assert remote.bank == "xp"
    assert remote.filename == "xp_2026_11.csv"

    invoice = credit_card.process_credit_card_invoice(remote.to_bytes_io())
    assert invoice.bank == "xp"
    assert invoice.total_amount == 120.50
    assert len(invoice.df) == 1


def test_fetch_latest_nubank_invoice_integrates_with_credit_card_pipeline():
    nu_csv = (
        "date,title,amount\n"
        "2026-11-15,Cafeteria Central,24.90\n"
        "2026-11-16,Pagamento recebido,-500.00\n"
    )
    resp = _mock_response(
        200,
        json_data={
            "bank": "nubank",
            "source": "gmail",
            "filename": "Nubank_2026-11-23.csv",
            "date": "2026-11-23T23:16:00+00:00",
            "csv_content": nu_csv,
        },
    )

    with patch("src.invoice_client.requests.get", return_value=resp):
        remote = invoice_client.fetch_latest_invoice("nubank", api_url="http://backend.local:7555")

    invoice = credit_card.process_credit_card_invoice(remote.to_bytes_io())
    assert invoice.bank == "nubank"
    assert invoice.total_amount == 24.90
    assert len(invoice.df) == 1


def test_fetch_latest_invoice_rejects_unsupported_bank():
    with pytest.raises(ValueError, match="não suportado"):
        invoice_client.fetch_latest_invoice("inter")


def test_fetch_latest_invoice_handles_connection_error():
    with patch(
        "src.invoice_client.requests.get",
        side_effect=requests.exceptions.ConnectionError("offline"),
    ):
        with pytest.raises(invoice_client.InvoiceClientError, match="Não foi possível conectar"):
            invoice_client.fetch_latest_invoice("xp", api_url="http://backend.local:7555")


def test_fetch_latest_invoice_propagates_backend_detail():
    resp = _mock_response(503, json_data={"detail": "XP_DRIVE_FOLDER_ID não configurado"})
    with patch("src.invoice_client.requests.get", return_value=resp):
        with pytest.raises(invoice_client.InvoiceClientError, match="XP_DRIVE_FOLDER_ID"):
            invoice_client.fetch_latest_invoice("xp", api_url="http://backend.local:7555")


def test_fetch_sheets_card_block_integrates_with_reconciler():
    resp = _mock_response(
        200,
        json_data={
            "bank": "xp",
            "mes": "novembro",
            "range": "G4:J98",
            "max_rows": 95,
            "rows": [
                ["Restaurante", "10/11/2026", "PADARIA CENTRAL", "32,50"],
            ],
        },
    )
    with patch("src.invoice_client.requests.get", return_value=resp) as mock_get:
        df_sheets, meta = invoice_client.fetch_sheets_card_block(
            "xp", "novembro", api_url="http://backend.local:7555"
        )

    mock_get.assert_called_once_with(
        "http://backend.local:7555/sheets/card-block",
        params={"bank": "xp", "mes": "novembro"},
        timeout=30,
    )
    assert meta["range"] == "G4:J98"
    assert len(df_sheets) == 1

    import pandas as pd
    df_fatura = pd.DataFrame([
        {"categoria": "Outros", "Data": "10/11/2026", "Estabelecimento": "PADARIA CENTRAL", "Valor": 32.50},
        {"categoria": "Mercado", "Data": "12/11/2026", "Estabelecimento": "SUPERMERCADO", "Valor": 110.00},
    ])
    df_rec, stats = reconciler.reconcile_transactions(df_sheets, df_fatura)
    assert stats["mantidos"] == 1
    assert stats["novos"] == 1
    assert df_rec.loc[df_rec["Estabelecimento"] == "PADARIA CENTRAL", "categoria"].iloc[0] == "Restaurante"


def test_write_sheets_card_block_formats_br_currency_and_posts():
    import pandas as pd

    df_rec = pd.DataFrame([
        {"categoria": "Restaurante", "Data": "10/11/2026", "Estabelecimento": "PADARIA", "Valor": 32.5},
    ])
    resp = _mock_response(
        200,
        json_data={
            "status": "success",
            "bank": "nubank",
            "mes": "novembro",
            "range": "G99:J200",
            "written_rows": 1,
        },
    )
    with patch("src.invoice_client.requests.post", return_value=resp) as mock_post:
        res = invoice_client.write_sheets_card_block(
            "nubank", "novembro", df_rec, api_url="http://backend.local:7555"
        )

    assert res["written_rows"] == 1
    mock_post.assert_called_once_with(
        "http://backend.local:7555/sheets/card-block",
        json={
            "bank": "nubank",
            "mes": "novembro",
            "rows": [["Restaurante", "10/11/2026", "PADARIA", "32,50"]],
        },
        timeout=30,
    )


def test_fetch_latest_itau_statement_decodes_pdf_base64():
    import base64

    fake_pdf = b"%PDF-1.4 fake content"
    resp = _mock_response(
        200,
        json_data={
            "bank": "itau",
            "source": "google_drive",
            "filename": "shareFile.pdf",
            "date": "2026-11-26T17:39:00Z",
            "pdf_base64": base64.b64encode(fake_pdf).decode("ascii"),
        },
    )
    with patch("src.invoice_client.requests.get", return_value=resp) as mock_get:
        remote = invoice_client.fetch_latest_statement("itau", api_url="http://backend.local:7555")

    mock_get.assert_called_once_with("http://backend.local:7555/statements/itau/latest", timeout=30)
    assert remote.bank == "itau"
    assert remote.filename == "shareFile.pdf"
    assert remote.to_bytes_io().read() == fake_pdf


def test_fetch_latest_bradesco_statement_integrates_with_checking_account():
    from src import checking_account

    brad_csv = (
        "Extrato de: Ag: 670 | Conta: 12345-6;;;;;\n"
        "Data;Histórico;Docto.;Crédito (R$);Débito (R$);Saldo (R$)\n"
        "05/11/2026;PIX ENVIADO;647349; ;250,00;934,94\n"
    )
    resp = _mock_response(
        200,
        json_data={
            "bank": "bradesco",
            "source": "google_drive",
            "filename": "bradesco.csv",
            "date": "2026-11-26T17:56:00Z",
            "csv_content": brad_csv,
        },
    )
    with patch("src.invoice_client.requests.get", return_value=resp) as mock_get:
        remote = invoice_client.fetch_latest_statement("bradesco", api_url="http://backend.local:7555")

    mock_get.assert_called_once_with("http://backend.local:7555/statements/bradesco/latest", timeout=30)
    df = checking_account.transform_bradesco(remote.to_bytes_io())
    assert len(df) == 1
    assert df.iloc[0]["valor (R$)"] == "-250,00"


def test_fetch_and_write_sheets_checking_block():
    import datetime
    import pandas as pd

    resp_get = _mock_response(
        200,
        json_data={
            "mes": "novembro",
            "range": "A4:E1000",
            "max_rows": 997,
            "rows": [
                ["Recebimentos", "30/10/2026", "Transf Saldo c/sal p/cc - Midway S/a Credito Financiamento", "BRAD", "5.025,57"],
                ["Adicionais", "30/10/2026", "Transf Saldo c/sal p/cc - Midway S/a Credito Financiamento", "BRAD", "1456,85"],
            ],
        },
    )
    with patch("src.invoice_client.requests.get", return_value=resp_get) as mock_get:
        df_sheets, meta = invoice_client.fetch_sheets_checking_block("novembro", api_url="http://backend.local:7555")

    mock_get.assert_called_once_with(
        "http://backend.local:7555/sheets/checking-block",
        params={"mes": "novembro"},
        timeout=30,
    )
    assert meta["range"] == "A4:E1000"
    assert len(df_sheets) == 2

    df_ext = pd.DataFrame([
        {"data": "28/10/2026", "lançamento": "PAGTO ANTIGO", "ag./origem": "BRAD", "valor (R$)": "-100,00"},
        {"data": "30/10/2026", "lançamento": "TRANSF SALDO C/SAL P/CC", "ag./origem": "BRAD", "valor (R$)": "5025,57"},
        {"data": "30/10/2026", "lançamento": "TRANSF SALDO C/SAL P/CC", "ag./origem": "BRAD", "valor (R$)": "1456,85"},
        {"data": "02/11/2026", "lançamento": "PIX ENVIADO - PADARIA", "ag./origem": "ITAU", "valor (R$)": "-25,00", "categoria": "Alimentação"},
    ])
    df_rec, stats = reconciler.reconcile_checking_transactions(
        df_sheets,
        df_ext,
        cutoff_date=datetime.date(2026, 10, 30),
    )
    assert stats["filtrados_por_corte"] == 1
    assert stats["mantidos"] == 2
    assert stats["novos"] == 1
    assert len(df_rec) == 3
    # Preserva categorias e descrição rica do Sheets nos dois recebimentos de 30/10
    row_5025 = df_rec[df_rec["Valor"] == 5025.57].iloc[0]
    row_1456 = df_rec[df_rec["Valor"] == 1456.85].iloc[0]
    assert row_5025["categoria"] == "Recebimentos"
    assert "Midway" in row_5025["Lançamento"]
    assert row_1456["categoria"] == "Adicionais"

    resp_post = _mock_response(
        200,
        json_data={"status": "success", "mes": "novembro", "range": "A4:E1000", "written_rows": 3},
    )
    with patch("src.invoice_client.requests.post", return_value=resp_post) as mock_post:
        res = invoice_client.write_sheets_checking_block("novembro", df_rec, api_url="http://backend.local:7555")

    assert res["written_rows"] == 3
    sent_rows = mock_post.call_args.kwargs["json"]["rows"]
    assert len(sent_rows) == 3
    assert sent_rows[0][3] == "BRAD"


def test_reconcile_checking_preserves_older_sheets_rows_outside_statement_window():
    import datetime
    import pandas as pd

    df_sheets = pd.DataFrame([
        {"categoria": "Recebimentos", "Data": "30/10/2026", "Lançamento": "Transf Saldo c/sal p/cc - Midway", "Banco": "BRAD", "Valor": 5025.57},
        {"categoria": "Adicionais", "Data": "30/10/2026", "Lançamento": "Transf Saldo c/sal p/cc - Midway", "Banco": "BRAD", "Valor": 1456.85},
    ])
    # Extrato novo já não contém 30/10 (janela móvel de 30 dias em 01/12)
    df_ext = pd.DataFrame([
        {"data": "02/11/2026", "lançamento": "PIX ENVIADO - MERCADO", "ag./origem": "ITAU", "valor (R$)": "-120,00", "categoria": "Mercado"},
    ])
    df_rec, stats = reconciler.reconcile_checking_transactions(
        df_sheets,
        df_ext,
        cutoff_date=datetime.date(2026, 11, 1),
    )

    assert len(df_rec) == 3
    assert stats["apenas_sheets"] == 2
    assert stats["novos"] == 1
    assert stats["removidos"] == 0
    assert list(df_rec["Data"]) == ["30/10/2026", "30/10/2026", "02/11/2026"]
    assert list(df_rec["_status"]) == [
        "Mantido (Apenas no Sheets)",
        "Mantido (Apenas no Sheets)",
        "Novo do Extrato",
    ]


def test_infer_checking_cutoff_date_uses_sheets_min_date_or_tab_month():
    import datetime
    import pandas as pd

    df_sheets = pd.DataFrame([
        {"Data": "05/11/2026"},
        {"Data": "30/10/2026"},
    ])
    assert reconciler.infer_checking_cutoff_date(df_sheets, "novembro", reference_year=2026) == datetime.date(2026, 10, 30)
    assert reconciler.infer_checking_cutoff_date(pd.DataFrame(), "novembro", reference_year=2026) == datetime.date(2026, 11, 1)
    assert reconciler.infer_checking_cutoff_date(pd.DataFrame(), "março", reference_year=2026) == datetime.date(2026, 3, 1)


def test_reconcile_checking_pre_deselects_previously_ignored_transactions():
    import pandas as pd

    ignored_sig = reconciler.build_checking_tx_signature(
        "07/12/2026", "BRAD", -908.91, "PAGTO ELETRON COBRANCA LELLO"
    )
    df_ext = pd.DataFrame([
        {"data": "07/12/2026", "lançamento": "PAGTO ELETRON COBRANCA LELLO", "ag./origem": "BRAD", "valor (R$)": "-908,91"},
        {"data": "07/12/2026", "lançamento": "PIX ENVIADO DES: FLAVIO", "ag./origem": "BRAD", "valor (R$)": "-2350,00"},
    ])
    df_rec, stats = reconciler.reconcile_checking_transactions(
        pd.DataFrame(),
        df_ext,
        ignored_signatures={ignored_sig},
    )

    assert stats["ignorados"] == 1
    assert stats["novos"] == 1
    row_ign = df_rec[df_rec["Valor"] == -908.91].iloc[0]
    row_new = df_rec[df_rec["Valor"] == -2350.00].iloc[0]
    assert bool(row_ign["_incluir"]) is False
    assert row_ign["_status"] == "Ignorado anteriormente"
    assert bool(row_new["_incluir"]) is True
    assert row_new["_status"] == "Novo do Extrato"
