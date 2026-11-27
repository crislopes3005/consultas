"""
Gerador do relatório final em Word (.docx) a partir do template do Brasil Participativo.

Uso no Streamlit:

    from relatorio_docx import montar_contexto, gerar_relatorio
    ctx = montar_contexto(...)
    docx_bytes = gerar_relatorio("template_relatorio.docx", ctx)
"""
import copy
import re
from collections import Counter
from io import BytesIO

import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.text.paragraph import Paragraph
from matplotlib.figure import Figure

COR_PRINCIPAL = "#002E73"
COR_SECUNDARIA = "#5A7BBF"
COR_TERCIARIA = "#A5B8E1"
COR_TEXTO = "#3C3C3C"

MESES = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]


# =====================================================================
# FORMATAÇÃO
# =====================================================================
def fmt_int(n):
    return f"{int(n):,}".replace(",", ".")


def plural(n, singular, plural_):
    return singular if int(n) == 1 else plural_


def dia_mes(d):
    d = pd.Timestamp(d)
    return f"{d.day:02d} de {MESES[d.month - 1]}"


def periodo_extenso(ini, fim):
    ini, fim = pd.Timestamp(ini), pd.Timestamp(fim)
    if ini == fim:
        return f"{ini.day:02d} de {MESES[ini.month - 1]} de {ini.year}"
    if (ini.month, ini.year) == (fim.month, fim.year):
        return f"{ini.day:02d} a {fim.day:02d} de {MESES[fim.month - 1]} de {fim.year}"
    return (f"{ini.day:02d} de {MESES[ini.month - 1]} de {ini.year} "
            f"a {fim.day:02d} de {MESES[fim.month - 1]} de {fim.year}")


def periodo_curto(ini, fim):
    ini, fim = pd.Timestamp(ini), pd.Timestamp(fim)
    if (ini.month, ini.year) == (fim.month, fim.year) and ini != fim:
        return f"{ini.day:02d} a {fim:%d/%m/%Y}"
    if ini == fim:
        return f"{ini:%d/%m/%Y}"
    return f"{ini:%d/%m/%Y} a {fim:%d/%m/%Y}"


def lista_pt(itens):
    itens = list(itens)
    if len(itens) <= 1:
        return "".join(itens)
    return ", ".join(itens[:-1]) + " e " + itens[-1]


def truncar(txt, n=120):
    txt = " ".join(str(txt).split())
    return txt if len(txt) <= n else txt[: n - 3].rstrip() + "..."


NOMES_DISPOSITIVO = {
    "desktop": "computador",
    "mobile": "smartphone",
    "mobile phone": "smartphone",
    "smartphone": "smartphone",
    "tablet": "tablet",
}


def nome_dispositivo(x):
    return NOMES_DISPOSITIVO.get(str(x).strip().lower(), str(x))


# =====================================================================
# GRÁFICOS (matplotlib, sem dependência de navegador)
# =====================================================================
def _fig(w=7.2, h=3.6):
    fig = Figure(figsize=(w, h), dpi=200)
    ax = fig.add_subplot(111)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color("#CCCCCC")
    ax.tick_params(colors="#666666", labelsize=8, length=0)
    ax.grid(axis="y", color="#E6E6E6", linewidth=0.8)
    ax.set_axisbelow(True)
    return fig, ax


def _png(fig):
    buf = BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", facecolor="white")
    buf.seek(0)
    return buf


def grafico_linhas_diario(df_agg):
    fig, ax = _fig()
    ax.plot(df_agg["Date"], df_agg["Users"], color=COR_SECUNDARIA, marker="o",
            markersize=3, linewidth=1.8, label="Visitantes")
    ax.plot(df_agg["Date"], df_agg["Views"], color=COR_PRINCIPAL, marker="o",
            markersize=3, linewidth=2.4, label="Visualizações")
    for x, y in zip(df_agg["Date"], df_agg["Views"]):
        ax.annotate(f"{int(y)}", (x, y), textcoords="offset points", xytext=(0, 5),
                    ha="center", fontsize=7, color="#555555")
    ax.set_ylim(bottom=0)
    ax.xaxis.set_major_formatter(__import__("matplotlib.dates", fromlist=["x"]).DateFormatter("%d/%m"))
    fig.autofmt_xdate(rotation=0, ha="center")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=2, frameon=False, fontsize=8)
    return _png(fig)


def grafico_barras_h(rotulos, valores, altura=3.6, cor=COR_PRINCIPAL):
    fig, ax = _fig(7.2, altura)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color="#E6E6E6", linewidth=0.8)
    pos = range(len(valores))
    ax.barh(list(pos), valores, color=cor, height=0.7)
    ax.set_yticks(list(pos))
    ax.set_yticklabels(rotulos, fontsize=8)
    ax.invert_yaxis()
    vmax = max(valores) if len(valores) else 1
    for i, v in enumerate(valores):
        ax.text(v + vmax * 0.01, i, f"{int(v)}", va="center", fontsize=8, color="#555555")
    ax.set_xlim(0, vmax * 1.1)
    return _png(fig)


def grafico_linha_simples(datas, valores):
    fig, ax = _fig()
    ax.plot(datas, valores, color=COR_PRINCIPAL, marker="o", markersize=3.5, linewidth=2)
    for x, y in zip(datas, valores):
        ax.annotate(f"{int(y)}", (x, y), textcoords="offset points", xytext=(0, 5),
                    ha="center", fontsize=8, color="#555555")
    ax.set_ylim(bottom=0, top=max(valores) * 1.15 if len(valores) else 1)
    ax.xaxis.set_major_formatter(__import__("matplotlib.dates", fromlist=["x"]).DateFormatter("%d/%m"))
    fig.autofmt_xdate(rotation=0, ha="center")
    return _png(fig)


def grafico_pizza(rotulos, valores):
    fig = Figure(figsize=(6.0, 3.6), dpi=200)
    ax = fig.add_subplot(111)
    cores = [COR_PRINCIPAL, COR_SECUNDARIA, COR_TERCIARIA, "#C9D3EA"][: len(valores)]
    ax.pie(valores, colors=cores, startangle=90, counterclock=False,
           autopct=lambda p: f"{p:.1f}%", pctdistance=0.7,
           textprops={"color": "white", "fontsize": 9, "fontweight": "bold"},
           wedgeprops={"linewidth": 1, "edgecolor": "white"})
    ax.legend(rotulos, loc="center left", bbox_to_anchor=(1.0, 0.5), frameon=False, fontsize=9)
    ax.set_aspect("equal")
    return _png(fig)


def imagem_pil(img):
    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


# =====================================================================
# CONTEXTO: textos e gráficos calculados a partir dos dados
# =====================================================================
def palavras_mais_frequentes(texto, stopwords, n=15):
    palavras = re.findall(r"[A-Za-zÀ-ÿ]{4,}", str(texto).lower())
    cont = Counter(p for p in palavras if p not in stopwords)
    return [p for p, _ in cont.most_common(n)]


def texto_nuvem_padrao(palavras):
    if not palavras:
        return ""
    destaque = ", ".join(f"\"{p}\"" for p in palavras[:10])
    return (f"A nuvem de palavras apresenta maior destaque para os termos {destaque}. "
            "[Complemente aqui a análise dos termos mais frequentes.]")


def texto_introducao_padrao(nome, periodo_ext):
    return (f"{nome} foi realizada na Plataforma Brasil Participativo, "
            f"no período de {periodo_ext}.\n\n"
            "Este relatório apresenta uma análise quantitativa sobre as contribuições "
            "recebidas durante o período da consulta e dados de acesso à página.")


def texto_consideracoes_padrao(nome):
    return (
        "A participação da sociedade em processos de consulta pública constitui um mecanismo "
        "previsto para ampliar a coleta de contribuições e subsidiar a elaboração, revisão e "
        "aperfeiçoamento de políticas, estratégias, programas e demais instrumentos da "
        "administração pública. Nesse contexto, a sistematização e a análise dos dados gerados "
        "durante o processo contribuem para o planejamento de futuras iniciativas participativas "
        "e para o aprimoramento contínuo dos mecanismos de participação.\n\n"
        "Da mesma forma, a divulgação dos resultados consolidados ao término da consulta favorece "
        "a transparência do processo, permitindo que os participantes e demais interessados "
        "tenham acesso às informações sobre as contribuições registradas e sobre o "
        "desenvolvimento da consulta pública.\n\n"
        f"Este relatório reúne os dados produzidos pela plataforma Brasil Participativo durante "
        f"o período de {nome}, constituindo um registro das informações de acesso, participação "
        "e contribuições recebidas. As informações apresentadas possuem caráter informativo e "
        "estatístico e devem ser consideradas em conjunto com outros documentos e registros "
        "produzidos no âmbito do processo participativo."
    )


def montar_contexto(*, nome, mes_ano, url, df_comentarios_validos, df_paragrafos,
                    df_pordia, df_paisestado, df_dispositivo, df_duracao,
                    imagem_nuvem=None, texto_intro=None, texto_nuvem=None,
                    texto_consideracoes=None, ini=None, fim=None):
    """Calcula números, textos e gráficos do relatório."""
    ini = pd.Timestamp(ini if ini is not None else df_pordia["Date"].min())
    fim = pd.Timestamp(fim if fim is not None else df_pordia["Date"].max())
    per_ext = periodo_extenso(ini, fim)

    # ---------- acesso ----------
    visitantes = int(df_pordia["Users"].sum())
    views = int(df_pordia["Views"].sum())
    rejeicao = df_pordia["Bounce Rate"].mean()
    rejeicao_txt = f"{rejeicao:.0%}" if pd.notna(rejeicao) else "-"
    seg = pd.to_numeric(df_duracao["Avg Session Duration (Sec)"], errors="coerce").median()
    if pd.isna(seg):
        duracao_txt = "não disponível"
    elif seg < 60:
        duracao_txt = f"{int(seg)} segundos"
    else:
        m = int(round(seg / 60))
        duracao_txt = f"{m} {plural(m, 'minuto', 'minutos')}"

    df_agg = (df_pordia.groupby("Date", as_index=False)[["Users", "Views"]]
              .sum().sort_values("Date"))
    picos = df_agg.sort_values("Views", ascending=False).head(2)
    frases_pico = [
        f"{dia_mes(r.Date)}, com {fmt_int(r.Views)} exibições de página e "
        f"{fmt_int(r.Users)} visitantes únicos"
        for r in picos.itertuples()
    ]
    if len(frases_pico) == 2:
        pico_txt = (f"O maior pico se deu no dia {frases_pico[0]}, e no dia {frases_pico[1]}.")
    elif frases_pico:
        pico_txt = f"O maior pico se deu no dia {frases_pico[0]}."
    else:
        pico_txt = ""

    # países / estados
    paises = df_paisestado["Country"].astype(str)
    n_outros = paises[paises.str.lower() != "brazil"].nunique()
    df_est = (df_paisestado[paises.str.lower() == "brazil"]
              .groupby("Region")["Sessions"].sum().sort_values(ascending=False))
    if len(df_est):
        top = list(df_est.head(3).items())
        txt_est = (f"No Brasil, a unidade da federação que mais visitou a página foi "
                   f"{top[0][0]}, com {fmt_int(top[0][1])} visitas")
        if len(top) >= 2:
            resto = [f"{r}, com {fmt_int(v)}" for r, v in top[1:]]
            txt_est += f", seguida de {lista_pt(resto)} visitas"
        txt_est += "."
    else:
        txt_est = ""
    texto_paises = (f"IPs de {n_outros} {plural(n_outros, 'país', 'países')}, além do Brasil, "
                    f"acessaram a página. {txt_est}").strip()

    # dispositivos
    disp = (df_dispositivo.groupby("Device Type")["Sessions"].sum()
            .sort_values(ascending=False))
    tot_disp = disp.sum()
    if len(disp) >= 2:
        d1, d2 = disp.index[0], disp.index[1]
        texto_disp = (f"A maioria das visitas à página se deu por {nome_dispositivo(d1)}, "
                      f"representando {disp.iloc[0] / tot_disp:.0%} dos acessos, seguida por "
                      f"{nome_dispositivo(d2)}, representando {disp.iloc[1] / tot_disp:.0%} dos acessos.")
        resumo_disp = (f"Os acessos ocorreram majoritariamente por {nome_dispositivo(d1)} "
                       f"({disp.iloc[0] / tot_disp:.0%}), seguidos de {nome_dispositivo(d2)} "
                       f"({disp.iloc[1] / tot_disp:.0%}).")
    elif len(disp) == 1:
        texto_disp = (f"Todas as visitas à página se deram por {nome_dispositivo(disp.index[0])}.")
        resumo_disp = f"Os acessos ocorreram por {nome_dispositivo(disp.index[0])}."
    else:
        texto_disp = resumo_disp = ""

    # ---------- consulta pública ----------
    n_contrib = int(df_comentarios_validos["id"].count())
    n_users = int(df_comentarios_validos["autor/id"].nunique())
    cont = df_paragrafos.sort_values("quantidade_comentarios", ascending=False)
    maximo = int(cont["quantidade_comentarios"].max()) if len(cont) else 0
    lideres = cont[cont["quantidade_comentarios"] == maximo]["descricao"].tolist() if maximo else []
    lideres = [f"“{truncar(x, 110)}”" for x in lideres[:3]]
    if not lideres:
        frase_lider = ""
    elif len(lideres) == 1:
        frase_lider = (f" O parágrafo com mais contribuições foi {lideres[0]}, "
                       f"com {maximo} {plural(maximo, 'contribuição', 'contribuições')}.")
    else:
        frase_lider = (f" Os parágrafos com mais contribuições foram {lista_pt(lideres)}, "
                       f"com {maximo} {plural(maximo, 'contribuição', 'contribuições')} cada.")

    por_dia = (df_comentarios_validos.groupby("data")["id"].count().reset_index()
               .sort_values("data"))
    if len(por_dia):
        linha_max = por_dia.sort_values("id", ascending=False).iloc[0]
        txt_dia = (f"Com um total de {int(linha_max['id'])} "
                   f"{plural(linha_max['id'], 'comentário', 'comentários')}, o dia "
                   f"{dia_mes(linha_max['data'])} registrou o maior volume de contribuições.")
    else:
        txt_dia = ""

    # ---------- gráficos ----------
    graficos = {}
    graficos["acesso_dia"] = grafico_linhas_diario(df_agg)
    if len(df_est):
        t10 = df_est.head(10)
        graficos["estados"] = grafico_barras_h(list(t10.index), list(t10.values),
                                               altura=max(2.0, 0.33 * len(t10) + 0.6))
    if len(disp):
        graficos["dispositivos"] = grafico_pizza([nome_dispositivo(x) for x in disp.index],
                                                 list(disp.values))
    top_par = cont.head(10)
    if len(top_par):
        graficos["paragrafos"] = grafico_barras_h(
            [truncar(x, 48) for x in top_par["descricao_curta"].fillna("")],
            list(top_par["quantidade_comentarios"]),
            altura=max(2.0, 0.38 * len(top_par) + 0.6))
    if len(por_dia):
        graficos["comentarios_dia"] = grafico_linha_simples(
            pd.to_datetime(por_dia["data"]), list(por_dia["id"]))
    if imagem_nuvem is not None:
        graficos["nuvem"] = imagem_nuvem

    # ---------- tabela ----------
    tabela = [
        (truncar(r.descricao_curta, 90), int(r.quantidade_comentarios), r.url_proposta)
        for r in cont.head(30).itertuples()
    ]

    # ---------- textos ----------
    resumo_exec_1 = (
        f"Este relatório documenta o resultado de {nome}, hospedada na plataforma Brasil "
        f"Participativo, no período de {per_ext}. Os dados apresentados são exclusivamente "
        "gerados pela plataforma e documentos e registros devem ser considerados para "
        "complementar as informações e refletir o processo como um todo."
    )
    resumo_acesso = (f" No período analisado, a página oficial recebeu {fmt_int(visitantes)} "
                     f"visitantes e foi exibida {fmt_int(views)} vezes. {resumo_disp}")
    resumo_consulta = (f" {fmt_int(n_contrib)} "
                       f"{plural(n_contrib, 'contribuição foi recebida', 'contribuições foram recebidas')} "
                       f"de {fmt_int(n_users)} {plural(n_users, 'usuário distinto', 'usuários distintos')}."
                       f"{frase_lider}")

    texto_acesso_1 = (
        f"A página da consulta pública recebeu, no período de {per_ext}, {fmt_int(visitantes)} "
        "visitantes, que é o número de indivíduos distintos que visitaram a página no período. "
        f"A página foi exibida {fmt_int(views)} vezes e a taxa de rejeição, ou seja, a quantidade "
        "de visitantes que acessaram apenas uma página antes de sair do site completamente, sem "
        f"interagir com qualquer outra, foi de {rejeicao_txt}. A duração média das visitas foi de "
        f"{duracao_txt}, entendendo-se visitas como o número total de sessões iniciadas por "
        "visitantes no site durante um período específico."
    )
    texto_acesso_2 = f"A página, durante o período analisado, teve alguns picos. {pico_txt}".strip()

    texto_consulta_1 = (
        f"Entre {per_ext}, {fmt_int(n_users)} {plural(n_users, 'usuário diferente contribuiu', 'usuários diferentes contribuíram')} "
        f"para {nome}. Foram {fmt_int(n_contrib)} {plural(n_contrib, 'contribuição', 'contribuições')} "
        f"ao todo.{frase_lider}"
    )

    return dict(
        nome=nome,
        periodo_curto=periodo_curto(ini, fim),
        mes_ano=mes_ano,
        url=url,
        kpi_views=fmt_int(views),
        kpi_visitantes=fmt_int(visitantes),
        kpi_contribuicoes=fmt_int(n_contrib),
        resumo_exec_1=resumo_exec_1,
        resumo_acesso=resumo_acesso,
        resumo_consulta=resumo_consulta,
        intro=texto_intro or texto_introducao_padrao(nome, per_ext),
        texto_acesso_1=texto_acesso_1,
        texto_acesso_2=texto_acesso_2,
        texto_paises=texto_paises,
        texto_disp=texto_disp,
        texto_consulta_1=texto_consulta_1,
        texto_dia=txt_dia,
        texto_nuvem=texto_nuvem or "",
        consideracoes=texto_consideracoes or texto_consideracoes_padrao(nome),
        graficos=graficos,
        tabela=tabela,
    )


# =====================================================================
# EDIÇÃO DO TEMPLATE
# =====================================================================
def _is_bold(r):
    rpr = r.find(qn("w:rPr"))
    if rpr is None:
        return False
    b = rpr.find(qn("w:b"))
    return b is not None and b.get(qn("w:val")) not in ("0", "false")


def _limpa_rpr(rpr):
    for tag in ("w:highlight", "w:shd"):
        for el in rpr.findall(qn(tag)):
            rpr.remove(el)
    return rpr


def _set_bold(rpr, bold):
    for tag in ("w:b", "w:bCs"):
        for el in rpr.findall(qn(tag)):
            rpr.remove(el)
    if bold:
        # w:b / w:bCs devem vir logo após rFonts, se existir
        b, bcs = OxmlElement("w:b"), OxmlElement("w:bCs")
        fonts = rpr.find(qn("w:rFonts"))
        if fonts is not None:
            fonts.addnext(b)
            b.addnext(bcs)
        else:
            rpr.insert(0, b)
            b.addnext(bcs)


def reescrever(p, partes):
    """Substitui o conteúdo de um parágrafo mantendo a formatação das runs originais.

    partes: lista de (estilo, texto), estilo = 'b' (negrito) ou 'n' (normal).
    '\n' no texto vira quebra de linha.
    """
    runs = [r for r in p._p.iter(qn("w:r"))]
    base_b = base_n = None
    for r in runs:
        if not any(c.tag == qn("w:t") for c in r):
            continue
        rpr = r.find(qn("w:rPr"))
        rpr = copy.deepcopy(rpr) if rpr is not None else OxmlElement("w:rPr")
        if _is_bold(r) and base_b is None:
            base_b = rpr
        elif not _is_bold(r) and base_n is None:
            base_n = rpr
    if base_b is None and base_n is None:
        base_n = OxmlElement("w:rPr")
    if base_b is None:
        base_b = copy.deepcopy(base_n)
        _set_bold(base_b, True)
    if base_n is None:
        base_n = copy.deepcopy(base_b)
        _set_bold(base_n, False)
    base_b, base_n = _limpa_rpr(base_b), _limpa_rpr(base_n)

    for r in runs:
        r.getparent().remove(r)
    for estilo, texto in partes:
        modelo = base_b if estilo == "b" else base_n
        linhas = texto.split("\n")
        r = OxmlElement("w:r")
        r.append(copy.deepcopy(modelo))
        for i, linha in enumerate(linhas):
            if i > 0:
                r.append(OxmlElement("w:br"))
            if linha:
                t = OxmlElement("w:t")
                t.text = linha
                t.set(qn("xml:space"), "preserve")
                r.append(t)
        p._p.append(r)


def _remover(p):
    p._p.getparent().remove(p._p)


def _limpar_mantendo_ppr(p):
    for child in list(p._p):
        if child.tag != qn("w:pPr"):
            p._p.remove(child)


def _hyperlink(p, url, texto, document, tamanho=Pt(9)):
    rid = document.part.relate_to(
        url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True)
    h = OxmlElement("w:hyperlink")
    h.set(qn("r:id"), rid)
    r = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    c = OxmlElement("w:color"); c.set(qn("w:val"), "1155CC"); rpr.append(c)
    u = OxmlElement("w:u"); u.set(qn("w:val"), "single"); rpr.append(u)
    sz = OxmlElement("w:sz"); sz.set(qn("w:val"), str(int(tamanho.pt * 2))); rpr.append(sz)
    r.append(rpr)
    t = OxmlElement("w:t"); t.text = texto; r.append(t)
    h.append(r)
    p._p.append(h)


def _sombrear(cell, cor):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), cor)
    tcpr.append(shd)


def _bordas_tabela(tbl):
    tblpr = tbl._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{lado}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:color"), "D9D9D9")
        borders.append(el)
    tblpr.append(borders)


# =====================================================================
# GERAÇÃO DO DOCUMENTO
# =====================================================================
def gerar_relatorio(template_path, ctx):
    doc = Document(template_path)
    P = list(doc.paragraphs)  # índices fixos do template original

    # ---------- capa ----------
    reescrever(P[41], [("b", f"\n{ctx['nome']}\n\n"), ("b", "Período:"),
                       ("n", f" {ctx['periodo_curto']}")])

    # ---------- autoridades (conforme relatório de referência) ----------
    reescrever(P[54], [("n", "Guilherme Castro Boulos")])
    reescrever(P[56], [("b", "Secretário-Executivo da Secretaria-Geral")])
    reescrever(P[57], [("n", "Josué Augusto do Amaral Rocha")])
    reescrever(P[59], [("b", "Secretária Nacional de Participação Social")])
    reescrever(P[60], [("n", "Izadora Gama Brito")])
    reescrever(P[62], [("b", "Diretor de Participação Digital e Comunicação em Rede")])
    reescrever(P[63], [("n", "Gabriel Reis Simeone")])
    for i in list(range(65, 95)) + list(range(96, 125)):
        _limpar_mantendo_ppr(P[i]) if "w:sectPr" in P[i]._p.xml else _remover(P[i])

    # ---------- expediente ----------
    reescrever(P[135], [("b", "Diretor de Participação Digital e Comunicação em Rede")])
    reescrever(P[136], [("n", "Gabriel Reis Simeone")])
    reescrever(P[139], [("n", "Dannytha Rayres Lopes Câmara")])
    reescrever(P[145], [("n", "Lucas Sousa Silva")])
    for i in range(152, 160):
        _remover(P[i])
    _limpar_mantendo_ppr(P[160])
    reescrever(P[164], [("n", ctx["mes_ano"])])
    # link de contato
    hl = P[172]._p.find(qn("w:hyperlink"))
    if hl is not None and ctx.get("url"):
        rid = hl.get(qn("r:id"))
        doc.part.rels[rid]._target = ctx["url"]
        for t in hl.iter(qn("w:t")):
            t.text = ""
        next(hl.iter(qn("w:t"))).text = ctx["url"]

    # ---------- sumário ----------
    reescrever(P[175], [("n", "Sumário Executivo\nIntrodução\nDados de acesso\n"
                              "Consulta Pública\nConsiderações finais")])

    # ---------- sumário executivo ----------
    reescrever(P[180], [("n", ctx["resumo_exec_1"])])
    # parágrafos separados (e não quebras de linha) para o texto justificado não esticar
    p_acesso = Paragraph(copy.deepcopy(P[180]._p), P[180]._parent)
    P[180]._p.addnext(p_acesso._p)
    reescrever(p_acesso, [("b", "Dados de acesso:"), ("n", ctx["resumo_acesso"])])
    reescrever(P[181], [("b", "Consulta Pública:"), ("n", ctx["resumo_consulta"])])

    # ---------- principais números ----------
    reescrever(P[190], [
        ("b", "\nExibições de página\n\n"), ("n", ctx["kpi_views"] + "\n"),
        ("b", "\nVisitantes\n\n"), ("n", ctx["kpi_visitantes"] + "\n"),
        ("b", "\nContribuições na consulta pública\n\n"), ("n", ctx["kpi_contribuicoes"] + "\n"),
    ])

    # ---------- introdução ----------
    reescrever(P[201], [("n", ctx["intro"])])
    _remover(P[202])
    # nota "etapa remota" é do template de processos com eventos; não se aplica aqui
    _limpar_mantendo_ppr(P[205])

    # ---------- corpo: remove Eventos/Propostas do template ----------
    for i in list(range(206, 233)) + list(range(234, 244)):
        _remover(P[i])
    ancora = P[233]  # carrega a quebra de seção; fica vazio no fim do corpo
    _limpar_mantendo_ppr(ancora)

    # helpers de inserção antes da âncora
    def titulo(texto, quebra=True):
        p = ancora.insert_paragraph_before(style="Heading 1")
        p.paragraph_format.page_break_before = quebra
        r = p.add_run(texto)
        r.font.color.rgb = RGBColor(0x15, 0x5B, 0xCB)  # mesmo azul dos títulos do template
        return p

    def paragrafo(texto, negrito=False, antes=10, depois=0):
        for bloco in [b for b in texto.split("\n\n") if b.strip()]:
            p = ancora.insert_paragraph_before()
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            pf = p.paragraph_format
            pf.space_before, pf.space_after = Pt(antes), Pt(depois)
            pf.line_spacing = 1.15
            r = p.add_run(bloco.strip())
            r.font.size = Pt(11)
            r.bold = negrito
        return None

    def subtitulo(texto):
        p = ancora.insert_paragraph_before()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(16)
        p.paragraph_format.keep_with_next = True
        r = p.add_run(texto)
        r.bold = True
        r.font.size = Pt(11)

    def imagem(chave, largura=15.0):
        buf = ctx["graficos"].get(chave)
        if buf is None:
            return
        buf.seek(0)
        p = ancora.insert_paragraph_before()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.line_spacing = 1.0  # o padrão do template (0,9) corta imagens
        p.add_run().add_picture(buf, width=Cm(largura))

    # ---------- dados de acesso ----------
    titulo("Dados de acesso", quebra=False)
    paragrafo(ctx["texto_acesso_1"], antes=14)
    paragrafo(ctx["texto_acesso_2"])
    subtitulo("Gráfico de exibições de página e visitantes únicos por dia")
    imagem("acesso_dia")
    paragrafo(ctx["texto_paises"])
    subtitulo("10 estados brasileiros com maior número de visitas")
    imagem("estados")
    paragrafo(ctx["texto_disp"])
    subtitulo("Dispositivo de entrada")
    imagem("dispositivos", largura=12.5)

    # ---------- consulta pública ----------
    titulo("Consulta Pública")
    paragrafo(ctx["texto_consulta_1"], antes=14)
    subtitulo("Quantidade de contribuições por parágrafo")
    imagem("paragrafos")
    paragrafo(ctx["texto_dia"])
    subtitulo("Quantidade de contribuições por dia")
    imagem("comentarios_dia")

    if ctx.get("texto_nuvem") or "nuvem" in ctx["graficos"]:
        p = ancora.insert_paragraph_before()
        p.paragraph_format.page_break_before = True
        p.paragraph_format.space_before = Pt(0)
        if ctx.get("texto_nuvem"):
            paragrafo(ctx["texto_nuvem"], antes=0)
        subtitulo("Nuvem de palavras")
        imagem("nuvem")

    paragrafo("Abaixo, apresentamos a tabela com a quantidade de contribuições por parágrafo:",
              antes=18)
    if ctx["tabela"]:
        tbl = doc.add_table(rows=1, cols=3)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = False
        _bordas_tabela(tbl)
        larguras = (Cm(10.6), Cm(2.6), Cm(1.8))
        cab = ("Título", "Total de comentários", "URL")
        for c, txt, w in zip(tbl.rows[0].cells, cab, larguras):
            c.width = w
            _sombrear(c, "2A5BB0")
            par = c.paragraphs[0]
            par.alignment = WD_ALIGN_PARAGRAPH.LEFT
            par.paragraph_format.space_before = Pt(2)
            par.paragraph_format.space_after = Pt(2)
            r = par.add_run(txt)
            r.bold = True
            r.font.size = Pt(9)
            r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        trpr = tbl.rows[0]._tr.get_or_add_trPr()
        th = OxmlElement("w:tblHeader")
        th.set(qn("w:val"), "true")
        trpr.append(th)
        for titulo_lin, total, link in ctx["tabela"]:
            cells = tbl.add_row().cells
            for c, w in zip(cells, larguras):
                c.width = w
                par = c.paragraphs[0]
                par.alignment = WD_ALIGN_PARAGRAPH.LEFT
                par.paragraph_format.space_before = Pt(2)
                par.paragraph_format.space_after = Pt(2)
            r = cells[0].paragraphs[0].add_run(str(titulo_lin))
            r.font.size = Pt(9)
            r = cells[1].paragraphs[0].add_run(str(total))
            r.font.size = Pt(9)
            if isinstance(link, str) and link.startswith("http"):
                _hyperlink(cells[2].paragraphs[0], link, "abrir", doc)
        ancora._p.addprevious(tbl._tbl)

    # ---------- considerações finais ----------
    titulo("Considerações finais")
    paragrafo(ctx["consideracoes"], antes=14)

    # metadados
    doc.core_properties.title = f"Relatório final – {ctx['nome']}"

    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()
