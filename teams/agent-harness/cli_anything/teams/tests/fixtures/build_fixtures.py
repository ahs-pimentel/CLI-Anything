#!/usr/bin/env python3
"""Regenerate the SYNTHETIC test fixtures.

Every name, registration number and line of speech here is invented. The files
only reproduce the *structure* Teams produces (see tests/TEST.md):

- ``reuniao_sintetica.vtt``: UTF-8 without BOM, CRLF, ``WEBVTT`` header,
  ``<guid>/<n>-<k>`` cue ids (``<n>`` out of order, starts in order), one
  ``<v Name>`` per cue with multi-line text, overlapping speech, `` - 1234``
  name suffixes, transcript starting at 00:05:12.
- ``reuniao_classica.docx``: classic layout (``0:0:0.0 --> 0:0:1.250`` / name /
  text in one paragraph separated by line breaks).
- ``reuniao_atual.docx``: current layout (title, date, duration, then
  ``Name<TAB or spaces>M:SS`` headers followed by text paragraphs).

Run: python build_fixtures.py   (writes next to this file)
"""

from __future__ import annotations

import os
import zipfile
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__))
GUID = "3f2a9c1e-7b4d-4e8a-9c2f-5d6e7f8a9b0c"

ANA = "Ana Beatriz Conceição - 4821"
JOAO = "João Pedro Araújo"
MARCIA = "Márcia D'Ávila - 0173"
LUIS = "Luís Gonçalves"

# (n, k, start, end, speaker, text lines)
VTT_CUES = [
    (1, 0, "00:05:12.480", "00:05:15.960", ANA,
     ["Bom dia, pessoal. Vamos começar a revisão do", "cronograma do portal de inscrições."]),
    (1, 1, "00:05:16.100", "00:05:19.300", ANA, ["A ideia é fechar hoje as datas da entrega."]),
    (3, 0, "00:05:20.050", "00:05:22.410", JOAO, ["Bom dia, Ana. Eu trouxe a planilha atualizada."]),
    (2, 0, "00:05:21.900", "00:05:23.000", MARCIA, ["Bom dia!"]),
    (3, 1, "00:05:23.200", "00:05:27.840", JOAO,
     ["Temos três pendências: o envio de e-mail,", "o relatório de inscritos e a tela de pagamento."]),
    (5, 0, "00:05:28.500", "00:05:31.120", MARCIA,
     ["Sobre o e-mail, o servidor de testes já está", "configurado."]),
    (5, 1, "00:05:40.200", "00:05:43.900", MARCIA, ["Só falta validar o modelo da mensagem."]),
    (6, 0, "00:05:44.600", "00:05:46.000", ANA, ["Ok."]),
    (4, 0, "00:05:46.300", "00:05:47.100", LUIS, ["Okay sure."]),
    (7, 0, "00:05:47.500", "00:05:52.250", LUIS,
     ["A tela de pagamento depende da integração", "com o banco, que deve sair até sexta-feira."]),
    (8, 0, "00:06:05.000", "00:06:09.500", LUIS,
     ["E o relatório de inscritos eu consigo entregar", "na próxima semana."]),
    (9, 0, "00:06:10.100", "00:06:14.800", ANA,
     ["Perfeito. Então ficam assim: e-mail com a Márcia,", "pagamento e relatório com o Luís."]),
    (9, 1, "00:06:14.900", "00:06:17.300", ANA, ["João, você atualiza o cronograma e envia para todos?"]),
    (10, 0, "00:06:17.000", "00:06:19.600", JOAO, ["Envio hoje à tarde. Obrigado, pessoal."]),
]


def build_vtt() -> str:
    lines = ["WEBVTT", ""]
    for n, k, start, end, speaker, text in VTT_CUES:
        lines.append(f"{GUID}/{n}-{k}")
        lines.append(f"{start} --> {end}")
        body = list(text)
        body[0] = f"<v {speaker}>{body[0]}"
        body[-1] = f"{body[-1]}</v>"
        lines.extend(body)
        lines.append("")
    return "\r\n".join(lines)


# ── library fixtures (generated at test time, file names in the
#    "[Client] - Project - Subject" pattern; everything invented) ──
RITA = "Rita Moreira - 3301"
CAIO = "Caio Nunes"
HELENA = "Helena Prado"
OTAVIO = "Otávio Lins - 7788"

# file name -> list of (start, end, speaker, text)
LIBRARY_MEETINGS = {
    "[Acme_RJ] - Portal do Aluno - Kickoff.vtt": [
        ("00:01:00.000", "00:01:04.000", RITA, "Bom dia. Hoje combinamos o escopo do portal."),
        ("00:01:04.500", "00:01:08.000", RITA, "A homologação fica para o fim do mês."),
        ("00:01:20.000", "00:01:24.000", CAIO, "Preciso do ambiente de testes antes disso."),
        ("00:01:25.000", "00:01:29.000", HELENA, "Eu cuido do acesso ao ambiente."),
        ("00:01:40.000", "00:01:44.000", RITA, "Combinado. Próxima reunião na semana que vem."),
    ],
    "[ACME_RJ]- Portal do Aluno - Revisão de requisitos.vtt": [
        ("00:00:05.000", "00:00:09.000", CAIO, "Revisei os requisitos do cadastro de alunos."),
        ("00:00:20.000", "00:00:25.000", HELENA, "O plano de HOMOLOGACAO precisa citar o cadastro."),
        ("00:00:26.000", "00:00:30.000", CAIO, "Concordo, e também o fluxo de matrícula."),
        ("00:00:45.000", "00:00:50.000", RITA, "Vou registrar isso na ata."),
    ],
    "[Lumen] - App de Frota - Homologação final .vtt": [
        ("00:00:10.000", "00:00:15.000", OTAVIO, "Começamos a homologação final do aplicativo de frota."),
        ("00:00:30.000", "00:00:35.000", HELENA, "A tela de rotas passou; a de abastecimento não."),
        ("00:00:50.000", "00:00:55.000", OTAVIO, "Então a Homologação fica pendente até sexta."),
    ],
    "reuniao_solta.vtt": [
        ("00:00:01.000", "00:00:04.000", CAIO, "Conversa rápida sem pauta definida."),
        ("00:00:20.000", "00:00:24.000", RITA, "Sem decisões registradas."),
    ],
}


def build_simple_vtt(cues, guid: str = GUID) -> str:
    """Teams-shaped VTT (CRLF, ``<guid>/<n>-0`` ids) from ``(start, end, speaker, text)``."""
    lines = ["WEBVTT", ""]
    for n, (start, end, speaker, text) in enumerate(cues, start=1):
        lines += [f"{guid}/{n}-0", f"{start} --> {end}", f"<v {speaker}>{text}</v>", ""]
    return "\r\n".join(lines)


def write_library_fixtures(directory: str) -> dict[str, str]:
    """Write :data:`LIBRARY_MEETINGS` into ``directory``; return name -> path."""
    os.makedirs(directory, exist_ok=True)
    out = {}
    for name, cues in LIBRARY_MEETINGS.items():
        path = os.path.join(directory, name)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(build_simple_vtt(cues))
        out[name] = path
    return out


_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""

_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""


def _run_xml(text: str) -> str:
    """One paragraph's runs: '\\n' -> <w:br/>, '\\t' -> <w:tab/>."""
    runs = []
    for i, line in enumerate(text.split("\n")):
        parts = []
        if i:
            parts.append("<w:br/>")
        for j, chunk in enumerate(line.split("\t")):
            if j:
                parts.append("<w:tab/>")
            if chunk:
                parts.append(f'<w:t xml:space="preserve">{escape(chunk)}</w:t>')
        runs.append(f"<w:r>{''.join(parts)}</w:r>")
    return "".join(runs)


def make_docx(path: str, paragraphs: list[str]) -> str:
    """Write a minimal valid .docx with one <w:p> per entry of ``paragraphs``."""
    body = "".join(f"<w:p>{_run_xml(p)}</w:p>" for p in paragraphs)
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}<w:sectPr/></w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _CONTENT_TYPES)
        zf.writestr("_rels/.rels", _RELS)
        zf.writestr("word/document.xml", document)
    return path


CLASSIC_PARAGRAPHS = [
    "0:0:0.0 --> 0:0:3.250\nAna Beatriz Conceição\nBom dia. Vamos revisar o cronograma do portal.",
    "0:0:3.900 --> 0:0:6.480\nAna Beatriz Conceição\nPrimeiro item: o envio de e-mails.",
    "0:0:6.520 --> 0:0:9.460\nMárcia D'Ávila\nO servidor de testes já está configurado.",
    "0:0:10.0 --> 0:0:12.200\nLuís Gonçalves\nA integração com o banco sai até sexta-feira.",
]

MODERN_PARAGRAPHS = [
    "Revisão do cronograma - portal de inscrições",
    "3 de outubro de 2026, 14:00",
    "12m 30s",
    "Ana Beatriz Conceição iniciou a transcrição",
    "Ana Beatriz Conceição\t0:03",
    "Bom dia, pessoal. Vamos começar pela lista de pendências.",
    "Márcia D'Ávila   0:15",
    "O servidor de e-mail de testes já está configurado.",
    "Falta só validar o modelo da mensagem.",
    "Luís Gonçalves   1:02",
    "A tela de pagamento depende da integração com o banco.",
    "Ana Beatriz Conceição\t1:40",
    "Perfeito, obrigada a todos.",
    "Ana Beatriz Conceição parou a transcrição",
]


def main() -> None:
    with open(os.path.join(HERE, "reuniao_sintetica.vtt"), "w", encoding="utf-8", newline="") as f:
        f.write(build_vtt())
    make_docx(os.path.join(HERE, "reuniao_classica.docx"), CLASSIC_PARAGRAPHS)
    make_docx(os.path.join(HERE, "reuniao_atual.docx"), MODERN_PARAGRAPHS)
    print("fixtures written to", HERE)


if __name__ == "__main__":
    main()
