"""
doc_html.py : la même mise en page que ProDoc (processor/word_pro.py), en HTML autonome, pour l'aperçu à l'écran.

Le rendu d'une spécification appelle les mêmes méthodes (cover, toc, h1, table, figure…) sur un ProDoc pour le
Word ou sur un HtmlDoc pour l'aperçu : les deux documents ont donc exactement le même contenu et la même charte
(Arial, titres en gras, filets pétrole, pas d'aplat). Lisible sur téléphone : tableaux défilants, marges réduites.
"""
from __future__ import annotations

import base64
import html
import io
from datetime import date
from typing import Iterable, List, Sequence, Tuple

PETROLE, ENCRE, GRIS, LIGNE = "#0B6E80", "#1A1A1A", "#4D4D4D", "#CFCFCF"

CSS = f"""
*{{box-sizing:border-box}}
body{{margin:0;font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.5;color:{ENCRE};background:#fff}}
.doc{{max-width:880px;margin:0 auto;padding:40px 36px 80px}}
.cover{{padding:24px 0 28px;border-bottom:3px solid {PETROLE};margin-bottom:28px}}
.kicker{{color:{PETROLE};font-weight:bold;font-size:14px;margin:0 0 8px}}
.title{{font-size:34px;font-weight:bold;line-height:1.1;margin:0 0 8px}}
.subtitle{{color:{GRIS};font-size:16px;margin:0 0 18px}}
.facts{{border-collapse:collapse;margin-top:10px}}
.facts td{{padding:6px 18px 6px 0;border-bottom:1px solid {LIGNE};vertical-align:top}}
.facts td:first-child{{color:{GRIS};font-size:13px;white-space:nowrap}}
.note{{color:{GRIS};font-size:13px;margin-top:18px}}
.toc{{margin:0 0 12px}}.toc h2{{font-size:20px;border-bottom:2px solid {PETROLE};padding-bottom:6px}}
.toc a{{color:{ENCRE};text-decoration:none;display:block;padding:3px 0}}.toc a:hover{{color:{PETROLE}}}
.toc .l2{{padding-left:22px;color:{GRIS};font-size:13px}}
h1{{font-size:22px;margin:44px 0 14px;padding-bottom:6px;border-bottom:2px solid {PETROLE}}}
h2{{font-size:17px;margin:28px 0 8px}}h3{{font-size:14.5px;margin:20px 0 6px}}
p{{margin:0 0 8px}}.muted{{color:{GRIS};font-size:13px}}
ul{{margin:0 0 10px;padding-left:22px}}li{{margin-bottom:3px}}
.callout{{font-size:15.5px;line-height:1.55;margin:0 0 16px}}
.figs{{display:flex;flex-wrap:wrap;margin:6px 0 18px}}
.fig{{padding:4px 22px 4px 0;margin-right:22px;border-right:1px solid {LIGNE}}}.fig:last-child{{border-right:0}}
.fig b{{display:block;font-size:30px;font-weight:normal;line-height:1.1}}.fig span{{color:{GRIS};font-size:12.5px}}
.scroll{{overflow-x:auto;margin:0 0 14px}}
table.t{{border-collapse:collapse;width:100%;font-size:13px}}
table.t th{{text-align:left;font-weight:bold;padding:6px 8px;border-bottom:2px solid {PETROLE};vertical-align:bottom}}
table.t td{{padding:6px 8px;border-bottom:1px solid {LIGNE};vertical-align:top}}
table.t td.n,table.t th.n{{text-align:right}}table.t td.b{{font-weight:bold}}
table.t .k{{color:{GRIS}}}
table.kv{{border-collapse:collapse;width:100%;margin:0 0 12px}}
table.kv td{{padding:5px 12px 5px 0;border-bottom:1px solid {LIGNE};vertical-align:top}}
table.kv td:first-child{{color:{GRIS};font-size:12.5px;width:28%}}
figure{{margin:8px 0 18px;text-align:center}}figure img{{max-width:100%;height:auto}}
img.zoom{{cursor:zoom-in}}
#loupe{{display:none;position:fixed;inset:0;background:rgba(255,255,255,.97);overflow:auto;z-index:9;cursor:zoom-out;padding:24px}}
#loupe.on{{display:block}}#loupe img{{display:block;margin:0 auto;max-width:none}}
figcaption{{font-size:12.5px;color:{GRIS};margin-top:4px}}figcaption b{{color:{ENCRE}}}
.foot{{margin-top:48px;padding-top:8px;border-top:1px solid {LIGNE};color:{GRIS};font-size:12px}}
table.t.g td,table.t.g th,table.kv.g td{{border:1px solid #A9C6CC;padding:8px 11px;line-height:1.45}}
table.t.g th{{background:{PETROLE};color:#fff;vertical-align:middle;border-color:{PETROLE}}}
table.kv.g td:first-child{{background:#E4F2F4;color:{ENCRE};font-weight:bold;font-size:13px;width:24%}}
table.kv.g{{margin-bottom:16px}}
.cover{{border-top:6px solid {PETROLE};border-bottom:0;padding-top:56px}}
.cover .title{{margin-bottom:10px}}.cover .subtitle{{padding-bottom:22px;border-bottom:3px solid {PETROLE};margin-bottom:30px}}
.idt{{font-weight:bold;margin:0 0 6px}}
table.val td{{height:40px}}table.val td.b{{background:#E4F2F4;width:22%}}
table.facts.g{{width:100%;max-width:620px}}table.facts.g td{{border:1px solid #A9C6CC;padding:8px 11px}}
table.facts.g td:first-child{{background:#E4F2F4;color:{ENCRE};font-weight:bold;width:34%}}
.cover .note{{margin-top:26px}}
@media (max-width:640px){{
 .doc{{padding:20px 14px 48px}}.title{{font-size:25px}}h1{{font-size:19px;margin-top:32px}}
 .fig{{padding-right:14px;margin-right:14px}}.fig b{{font-size:24px}}
 table.kv td:first-child{{width:38%}}
}}
@media print{{h1{{page-break-before:always}}.toc+h1{{page-break-before:auto}}}}
"""


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""))


def _lines(s) -> str:
    return "<br>".join(_e(l) for l in str(s if s is not None else "").split("\n"))


# grandes figures : agrandies au clic dans un calque défilable, refermé par un clic ou Échap
ZOOM = ('<div id="loupe"><img alt=""></div><script>(function(){var l=document.getElementById("loupe"),i=l.firstChild;'
        'document.addEventListener("click",function(e){var t=e.target;if(t.classList&&t.classList.contains("zoom")){'
        'i.src=t.src;i.style.width=t.dataset.w+"px";l.classList.add("on");l.scrollTo(0,0);}else if(l.contains(t)){l.classList.remove("on");}});'
        'document.addEventListener("keydown",function(e){if(e.key==="Escape")l.classList.remove("on");});})();</script>')

class HtmlDoc:
    """Même interface que ProDoc pour ce que les spécifications utilisent ; .bytes() renvoie la page HTML."""

    def __init__(self, title: str, subtitle: str = "", header_label: str = "", part_breaks: bool = True, grille: bool = True):
        self.title, self.subtitle = title, subtitle
        self.g = " g" if grille else ""
        self.parts: List[str] = []
        self.heads: List[Tuple[int, str, str]] = []
        self._figures = 0
        self._toc_at = -1

    def _anchor(self, level: int, text: str) -> str:
        a = f"s{len(self.heads) + 1}"
        self.heads.append((level, a, text))
        return a

    def cover(self, kicker: str, facts: Sequence[tuple] = (), note: str = "", validation: Sequence[tuple] = ()):
        rows = "".join(f"<tr><td>{_e(k)}</td><td>{_e(v)}</td></tr>" for k, v in facts if v)
        circuit = ""
        if validation:
            circuit = ('<p class="idt" style="margin-top:22px">Circuit de validation</p><div class="scroll"><table class="t g val"><thead><tr>'
                       + "".join(f"<th>{h}</th>" for h in ("", "Nom", "Fonction", "Date", "Visa")) + "</tr></thead><tbody>"
                       + "".join(f'<tr><td class="b">{_e(r)}</td><td>{_e(n)}</td><td></td><td></td><td></td></tr>' for r, n in validation)
                       + "</tbody></table></div>")
        self.parts.append(f'<div class="cover"><p class="kicker">{_e(kicker)}</p><p class="title">{_e(self.title)}</p>'
                          + (f'<p class="subtitle">{_e(self.subtitle)}</p>' if self.subtitle else "")
                          + (f'<p class="idt">Identification du document</p><table class="facts{self.g}">{rows}</table>' if rows else "")
                          + circuit
                          + (f'<p class="note">{_e(note)}</p>' if note else "") + "</div>")

    def toc(self, title: str = "Sommaire"):
        self._toc_at = len(self.parts)
        self._toc_title = title
        self.parts.append("")

    def h1(self, text: str):
        self.parts.append(f'<h1 id="{self._anchor(1, text)}">{_e(text)}</h1>')

    def h2(self, text: str):
        self.parts.append(f'<h2 id="{self._anchor(2, text)}">{_e(text)}</h2>')

    def h3(self, text: str):
        self.parts.append(f"<h3>{_e(text)}</h3>")

    def para(self, text: str, size: float = 10, color: str = "", italic=False, bold=False, after: float = 5, keep: bool = False):
        style = ("font-style:italic;" if italic else "") + ("font-weight:bold;" if bold else "")
        self.parts.append(f'<p{f" style={chr(34)}{style}{chr(34)}" if style else ""}>{_lines(text)}</p>')

    def muted(self, text: str):
        self.parts.append(f'<p class="muted">{_lines(text)}</p>')

    def bullets(self, items: Iterable[str]):
        items = [i for i in items if i]
        if items:
            self.parts.append("<ul>" + "".join(f"<li>{_lines(i)}</li>" for i in items) + "</ul>")

    def callout(self, text: str, **_):
        self.parts.append(f'<p class="callout">{_lines(text)}</p>')

    def key_figures(self, figures: Sequence[tuple]):
        self.parts.append('<div class="figs">' + "".join(f'<div class="fig"><b>{_e(v)}</b><span>{_e(l)}</span></div>'
                                                         for v, l in figures) + "</div>")

    def fields(self, pairs: Sequence[tuple], label_cm: float = 4):
        pairs = [(k, v) for k, v in pairs if v]
        if pairs:
            self.parts.append(f'<table class="kv{self.g}">' + "".join(f"<tr><td>{_e(k)}</td><td>{_lines(v)}</td></tr>" for k, v in pairs) + "</table>")

    def table(self, headers: Sequence[str], rows: Sequence[Sequence], widths_cm: Sequence[float] = (), num_cols: Sequence[int] = (),
              bold_first: bool = False, size: float = 9):
        total = sum(widths_cm) or 1
        cols = "".join(f'<col style="width:{100 * w / total:.1f}%">' for w in widths_cm)
        th = "".join(f'<th{" class=" + chr(34) + "n" + chr(34) if i in num_cols else ""}>{_e(h)}</th>' for i, h in enumerate(headers))
        body = []
        for row in rows:
            tds = []
            for i, v in enumerate(row):
                lines = str(v if v is not None else "").split("\n")
                out = []
                for li, line in enumerate(lines):
                    if li > 0 and " : " in line and len(line.split(" : ", 1)[0]) < 24:
                        k, val = line.split(" : ", 1)
                        out.append(f'<span class="k">{_e(k)} : </span>{_e(val)}')
                    elif li == 0 and i == 1 and len(lines) > 1:
                        out.append(f"<b>{_e(line)}</b>")
                    else:
                        out.append(_e(line))
                cls = "n" if i in num_cols else ("b" if bold_first and i == 0 else "")
                tds.append(f'<td{" class=" + chr(34) + cls + chr(34) if cls else ""}>{"<br>".join(out)}</td>')
            body.append("<tr>" + "".join(tds) + "</tr>")
        self.parts.append(f'<div class="scroll"><table class="t{self.g}"><colgroup>{cols}</colgroup><thead><tr>{th}</tr></thead>'
                          f'<tbody>{"".join(body)}</tbody></table></div>')

    def figure(self, data, caption: str, max_width_cm: float = 17, max_height_cm: float = 21, border: bool = False,
               paysage: bool = False):
        if not data:
            return False
        if isinstance(data, str):
            src = data if data.startswith("data:") else ""
        else:
            mime = "image/jpeg" if data[:2] == b"\xff\xd8" else "image/png"
            src = f"data:{mime};base64," + base64.b64encode(data).decode()
        if not src:
            return False
        self._figures += 1
        zoom = ""
        if paysage and not isinstance(data, str):
            # figure du moteur plus large que la colonne : un clic l'ouvre à sa taille réelle, défilable
            try:
                from PIL import Image
                w = Image.open(io.BytesIO(data)).size[0] / (1.5 if data[:2] == b"\xff\xd8" else 2)
                if w > 830:
                    zoom = f' class="zoom" data-w="{int(w)}" title="Cliquer pour agrandir"'
            except Exception:
                pass
        self.parts.append(f'<figure><img{zoom} src="{src}" alt="{_e(caption)}" style="max-width:{max_width_cm / 17 * 100:.0f}%">'
                          f"<figcaption><b>Figure {self._figures}.</b> {_e(caption)}</figcaption></figure>")
        return True

    def page_break(self):
        pass

    def bytes(self) -> bytes:
        parts = list(self.parts)
        if self._toc_at >= 0:
            links = "".join(f'<a class="l{lvl}" href="#{a}">{_e(t)}</a>' for lvl, a, t in self.heads)
            parts[self._toc_at] = f'<nav class="toc"><h2>{_e(self._toc_title)}</h2>{links}</nav>'
        page = (f'<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">'
                f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{_e(self.title)}</title>'
                f"<style>{CSS}</style></head><body><main class=\"doc\">{''.join(parts)}"
                f'<p class="foot">{_e(self.title)}. Édité le {date.today().strftime("%d/%m/%Y")}.</p></main>{ZOOM}</body></html>')
        return page.encode("utf-8")
