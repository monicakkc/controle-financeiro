import unittest

from dashboard.ofx import read_ofx


class ReadOfxTests(unittest.TestCase):
    def test_reads_sgml_bank_transaction_and_fitid(self):
        sample = b"""OFXHEADER:100
DATA:OFXSGML
VERSION:102
ENCODING:USASCII
CHARSET:1252
<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><BANKTRANLIST>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261212120000[-3:BRT]<TRNAMT>-123.45<FITID>txn-001<NAME>Mercado &amp; Caf\xe9
</STMTTRN></BANKTRANLIST></STMTRNRS></STMTTRNRS></BANKMSGSRSV1></OFX>"""

        headers, rows = read_ofx(sample)

        self.assertEqual(headers, ["DTPOSTED", "NAME", "TRNAMT", "FITID"])
        self.assertEqual(rows, [{
            "DTPOSTED": "20261212",
            "NAME": "Mercado & Café",
            "TRNAMT": "-123.45",
            "FITID": "txn-001",
            "TRNTYPE": "DEBIT",
            "_kind": "bank",
        }])

    def test_reads_credit_card_statement(self):
        sample = b"""OFXHEADER:100
DATA:OFXSGML
VERSION:102
ENCODING:USASCII
CHARSET:1252
<OFX><CREDITCARDMSGSRSV1><CCSTMTTRNRS><CCSTMTRS><BANKTRANLIST>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261210120000[-3:BRT]<TRNAMT>-80.00<FITID>cc-001<NAME>Loja QA
</STMTTRN></BANKTRANLIST></CCSTMTRS></CCSTMTTRNRS></CREDITCARDMSGSRSV1></OFX>"""

        headers, rows = read_ofx(sample)

        self.assertEqual(headers, ["DTPOSTED", "NAME", "TRNAMT", "FITID"])
        self.assertEqual(rows, [{
            "DTPOSTED": "20261210",
            "NAME": "Loja QA",
            "TRNAMT": "-80.00",
            "FITID": "cc-001",
            "TRNTYPE": "DEBIT",
            "_kind": "credit_card",
        }])

    def test_rejects_ofx_without_transactions(self):
        with self.assertRaisesRegex(ValueError, "Não encontrei transações"):
            read_ofx(b"<OFX><BANKMSGSRSV1><STMTRS></STMTRS></BANKMSGSRSV1></OFX>")


if __name__ == "__main__":
    unittest.main()
