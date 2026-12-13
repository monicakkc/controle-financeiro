import html
import re


MAX_OFX_ROWS = 2000


def read_ofx(raw):
    header = raw[:4096].decode("ascii", errors="ignore")
    charset_match = re.search(r"(?im)^CHARSET\s*:\s*([^\s]+)", header)
    charset = charset_match.group(1).strip().upper() if charset_match else ""
    encoding_aliases = {
        "1252": "cp1252",
        "ANSI": "cp1252",
        "65001": "utf-8",
        "UTF-8": "utf-8",
        "UNICODE": "utf-8",
    }
    encodings = [encoding_aliases.get(charset, charset.lower())] if charset else []
    encodings.extend(("utf-8-sig", "cp1252"))
    text = None
    for encoding in dict.fromkeys(encodings):
        try:
            text = raw.decode(encoding)
            break
        except (LookupError, UnicodeDecodeError):
            continue
    if text is None:
        raise ValueError("Não consegui ler a codificação deste OFX. Exporte novamente em UTF-8 ou Windows-1252.")
    if re.search(r"<CCSTMTRS\b", text, re.IGNORECASE):
        raise ValueError("Este arquivo parece ser um extrato de cartão de crédito. Importe-o na área Cartões para evitar duplicar as compras.")

    starts = list(re.finditer(r"<STMTTRN\b[^>]*>", text, re.IGNORECASE))
    if not starts:
        raise ValueError("Não encontrei transações bancárias neste OFX.")

    def value(block, tag):
        match = re.search(rf"<{tag}\s*>\s*([^<\r\n]*)", block, re.IGNORECASE)
        return html.unescape(match.group(1).strip()) if match else ""

    headers = ["DTPOSTED", "NAME", "TRNAMT", "FITID"]
    rows = []
    for index, start in enumerate(starts):
        end = starts[index + 1].start() if index + 1 < len(starts) else len(text)
        block = text[start.end():end]
        bank_end = re.search(r"</BANKTRANLIST\b", block, re.IGNORECASE)
        if bank_end:
            block = block[:bank_end.start()]
        date_value = value(block, "DTPOSTED")
        date_digits = re.match(r"\d{8}", date_value)
        description = value(block, "NAME") or value(block, "MEMO") or value(block, "CHECKNUM")
        rows.append({
            "DTPOSTED": date_digits.group(0) if date_digits else date_value,
            "NAME": description,
            "TRNAMT": value(block, "TRNAMT"),
            "FITID": value(block, "FITID"),
        })
        if len(rows) > MAX_OFX_ROWS:
            raise ValueError(f"O arquivo excede o limite de {MAX_OFX_ROWS} transações.")
    return headers, rows
