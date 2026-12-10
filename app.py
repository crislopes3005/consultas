import streamlit as st
import pandas as pd
import plotly.express as px
from wordcloud import WordCloud, STOPWORDS
import matplotlib.pyplot as plt
from pathlib import Path

from relatorio_docx import (
    MESES, gerar_relatorio, imagem_pil, montar_contexto,
    palavras_mais_frequentes, texto_consideracoes_padrao,
    texto_introducao_padrao, texto_nuvem_padrao, periodo_extenso,
)

# =========================
# CONFIG
# =========================
COR_PRINCIPAL = "#002E73"

st.set_page_config(layout="wide")

# =========================
# UPLOAD
# =========================
st.sidebar.header("📂 Base de dados")

arquivo_upload = st.sidebar.file_uploader(
    "Envie um arquivo Excel",
    type=["xlsx"]
)

if arquivo_upload:
    df_comentarios = pd.read_excel(arquivo_upload, sheet_name='comentarios')
    df_paragrafos = pd.read_excel(arquivo_upload, sheet_name='paragrafos')
    df_pordia = pd.read_excel(arquivo_upload, sheet_name='pordia')
    df_paisestado = pd.read_excel(arquivo_upload, sheet_name='paisestado')
    df_dispositivo = pd.read_excel(arquivo_upload, sheet_name='dispositivo')
else:
    st.warning("Envie um arquivo para continuar")
    st.stop()

# =========================
# TRATAMENTOS
# =========================

# Datas
df_comentarios['data_publicacao'] = pd.to_datetime(
    df_comentarios['data_publicacao'],
    format='%d/%m/%Y %H:%M',
    errors='coerce'
)

df_comentarios['data'] = df_comentarios['data_publicacao'].dt.date
df_pordia['Date'] = pd.to_datetime(df_pordia['Date'], dayfirst=True)

# Comentários válidos: não deletados e que não sejam respostas
df_comentarios['deletado_em'] = df_comentarios['deletado_em'].replace(
    ['', ' ', 'NULL', 'null', 'None'],
    pd.NA
)

df_comentarios_validos = df_comentarios[
    df_comentarios['deletado_em'].isna() &
    (df_comentarios['tipo_contribuicao'].astype(str).str.strip() != "Resposta à contribuição")
].copy()

# Descrição curta
df_paragrafos['descricao_curta'] = df_paragrafos['descricao'].apply(
    lambda x: (
        lambda cleaned: cleaned[:60] + "..." if len(cleaned) > 60 else cleaned
    )(' '.join(x.split()) if isinstance(x, str) else x)
    if isinstance(x, str) else x
)

# Contagem de comentários por parágrafo, a partir da aba comentarios
contagem_paragrafos = (
    df_comentarios_validos
    .groupby('id_paragrafo')['id']
    .count()
    .rename('quantidade_comentarios')
    .reset_index()
)

df_paragrafos = (
    df_paragrafos
    .drop(columns='quantidade_comentarios', errors='ignore')
    .merge(
        contagem_paragrafos,
        left_on='id_proposta',
        right_on='id_paragrafo',
        how='left'
    )
    .drop(columns='id_paragrafo')
)
df_paragrafos['quantidade_comentarios'] = (
    df_paragrafos['quantidade_comentarios'].fillna(0).astype(int)
)

# Comentários por parágrafo, direto da aba comentarios (gráfico, tabela e relatório)
def _encurtar(x, n=60):
    if not isinstance(x, str):
        return x
    limpo = ' '.join(x.split())
    return limpo[:n] + "..." if len(limpo) > n else limpo

df_por_paragrafo = (
    df_comentarios_validos
    .groupby('id_paragrafo')
    .agg(
        descricao=('titulo_paragrafo', 'first'),
        quantidade_comentarios=('id', 'count')
    )
    .reset_index()
)
df_por_paragrafo['descricao_curta'] = df_por_paragrafo['descricao'].apply(_encurtar)

# Link do parágrafo (vem da aba paragrafos, se existir correspondência)
df_por_paragrafo = df_por_paragrafo.merge(
    df_paragrafos[['id_proposta', 'url_proposta']].drop_duplicates('id_proposta'),
    left_on='id_paragrafo',
    right_on='id_proposta',
    how='left'
).drop(columns='id_proposta')

# Estados
df_paisestado['Region'] = df_paisestado['Region'].str.title()

# Duração (limpeza)
df_pordia['Avg Session Duration (Sec)'] = pd.to_numeric(
    df_pordia['Avg Session Duration (Sec)'],
    errors='coerce'
)

df_duracao = df_pordia[
    (df_pordia['Avg Session Duration (Sec)'] > 0) &
    (df_pordia['Avg Session Duration (Sec)'] < 3600)
]

# =========================
# KPIs
# =========================
st.divider()

col1, col2, col3 = st.columns(3)
col1.metric("Comentários", df_comentarios_validos['id'].count())
col2.metric("Proponentes distintos", df_comentarios_validos['autor/id'].nunique())
col3.metric("Parágrafos", df_paragrafos['id_proposta'].nunique())

st.divider()

col4, col5, col6, col7, col8 = st.columns(5)

col4.metric("Visitantes únicos", df_pordia['Users'].sum())
col5.metric("Visualizações", df_pordia['Views'].sum())
col6.metric("Taxa de rejeição", f"{df_pordia['Bounce Rate'].mean():.2%}")

avg_sec = pd.to_numeric(
    df_duracao['Avg Session Duration (Sec)'],
    errors='coerce'
).median()

if pd.isna(avg_sec):
    duracao_media = "0m 0s"
else:
    duracao_media = f"{int(avg_sec // 60)}m {int(avg_sec % 60)}s"

col7.metric("Duração média", duracao_media)

col8.metric("Países distintos", df_paisestado['Country'].nunique())

st.divider()

# =========================
# KPIs DE PARTICIPAÇÃO NOS PARÁGRAFOS
# =========================
st.subheader("Distribuição de participação nos parágrafos")

total = len(df_paragrafos)

sem_comentario = (df_paragrafos['quantidade_comentarios'] == 0).sum()

ate_5 = (
    (df_paragrafos['quantidade_comentarios'] >= 1) &
    (df_paragrafos['quantidade_comentarios'] <= 5)
).sum()

mais_de_5 = (df_paragrafos['quantidade_comentarios'] > 5).sum()

pct_sem = sem_comentario / total
pct_ate5 = ate_5 / total
pct_mais5 = mais_de_5 / total

col1, col2, col3 = st.columns(3)

col1.metric("Sem contribuições", f"{pct_sem:.0%}")
col2.metric("1 a 5 contribuições", f"{pct_ate5:.0%}")
col3.metric("Mais de 5 contribuições", f"{pct_mais5:.0%}")

# =========================
# GRÁFICOS
# =========================

# 🔹 Comentários por parágrafo
st.subheader("Comentários por parágrafo")

fig1 = px.bar(
    df_por_paragrafo.sort_values('quantidade_comentarios').tail(10),
    y="descricao_curta",
    x="quantidade_comentarios",
    orientation="h",
    text="quantidade_comentarios",
    color_discrete_sequence=[COR_PRINCIPAL]
)

fig1.update_traces(textposition="outside")
fig1.update_layout(xaxis_title=None, yaxis_title=None)
st.plotly_chart(fig1, use_container_width=True)

# 🔹 Comentários por dia
st.subheader("Comentários por dia")

comentarios_dia = df_comentarios_validos.groupby('data')['id'].count().reset_index()

fig2 = px.line(
    comentarios_dia.sort_values('data'),
    x='data',
    y='id',
    markers=True,
    text='id',
    color_discrete_sequence=[COR_PRINCIPAL]
)

fig2.update_traces(textposition="top center")
fig2.update_layout(xaxis_title=None, yaxis_title=None)
st.plotly_chart(fig2, use_container_width=True)

# 🔹 Visitantes e visualizações por dia
st.subheader("Visitantes e visualizações por dia")

df_agg = df_pordia.groupby('Date', as_index=False)[['Users', 'Views']].sum()
df_agg = df_agg.sort_values('Date')

# 🔹 Visitantes (base)
fig3 = px.line(
    df_agg,
    x='Date',
    y='Users',
    markers=True,
    color_discrete_sequence=["#5A7BBF"]
)

# 🔥 GARANTIR legenda correta
fig3.data[0].name = "Visitantes"
fig3.data[0].showlegend = True

# 🔹 Visualizações (com rótulo)
fig3.add_scatter(
    x=df_agg['Date'],
    y=df_agg['Views'],
    mode='lines+markers+text',
    name='Visualizações',
    text=df_agg['Views'],
    textposition='top center',
    line=dict(color=COR_PRINCIPAL, width=3),
    showlegend=True
)

# 🔹 Layout
fig3.update_layout(
    xaxis_title=None,
    yaxis_title=None,
    hovermode="x unified",
    legend=dict(
        orientation="h",   # horizontal
        yanchor="top",
        y=-0.2,            # posição abaixo do gráfico
        xanchor="center",
        x=0.5              # centralizado
    )
)

st.plotly_chart(fig3, use_container_width=True)

# 🔹 Top 10 estados
st.subheader("Top 10 estados com mais visitas")

df_estados = df_paisestado[df_paisestado['Country'].str.lower() == 'brazil']
df_estados = df_estados.groupby('Region')['Sessions'].sum().reset_index()
df_estados = df_estados.sort_values('Sessions', ascending=True).tail(10)

fig4 = px.bar(
    df_estados,
    x='Sessions',
    y='Region',
    orientation='h',
    text='Sessions',
    color_discrete_sequence=[COR_PRINCIPAL]
)

fig4.update_traces(textposition="outside")
fig4.update_layout(xaxis_title=None, yaxis_title=None)
st.plotly_chart(fig4, use_container_width=True)

# 🔹 Dispositivos
st.subheader("Acesso por dispositivo")

fig5 = px.pie(
    df_dispositivo,
    names='Device Type',
    values='Sessions',
    color_discrete_sequence=[COR_PRINCIPAL, "#5A7BBF", "#A5B8E1"]
)

fig5.update_traces(textinfo='percent+label')
st.plotly_chart(fig5, use_container_width=True)

# =========================
# TABELA FINAL
# =========================
st.subheader("Detalhamento dos parágrafos")

df_tabela = df_por_paragrafo[['descricao_curta', 'quantidade_comentarios', 'url_proposta']].copy()
df_tabela = df_tabela.sort_values('quantidade_comentarios', ascending=False).head(20)

df_tabela['🔗'] = df_tabela['url_proposta'].apply(
    lambda x: f'<a href="{x}" target="_blank">🔗</a>' if isinstance(x, str) else ''
)

st.markdown(
    df_tabela[['descricao_curta', 'quantidade_comentarios', '🔗']]
    .rename(columns={
        'descricao_curta': 'Descrição',
        'quantidade_comentarios': 'Comentários'
    })
    .to_html(escape=False, index=False),
    unsafe_allow_html=True
)

# =========================
# NUVEM DE PALAVRAS
# =========================
st.subheader("Nuvem de palavras dos comentários")

texto = " ".join(df_comentarios_validos['texto'].dropna().astype(str))

stopwords = set(STOPWORDS)

stopwords.update([
    # artigos
    "o", "a", "os", "as", "um", "uma", "uns", "umas",

    # preposições
    "de", "da", "do", "das", "dos",
    "em", "no", "na", "nos", "nas",
    "para", "por", "com", "sem",
    "sob", "sobre", "entre", "até",
    "desde", "contra", "perante",
    "ante", "após", "trás",

    # contrações comuns
    "ao", "aos", "à", "às",
    "pelo", "pela", "pelos", "pelas",
    "num", "numa", "nuns", "numas",
    "dum", "duma", "duns", "dumas",

    # pronomes e conectivos (melhora muito a nuvem)
    "que", "se", "isso", "isto", "aquele", "aquela",
    "ele", "ela", "eles", "elas",
    "me", "te", "lhe", "nos", "vos",
    "eu", "tu", "você", "vocês",
    "nós", "eles", "elas",
    "qual", "quais", "quem",
    "onde", "quando", "como",

    # conectores muito comuns
    "e", "ou", "mas", "porque", "pois", "logo",
    "também", "já", "ainda", "muito", "mais",
    "menos", "tudo", "todos", "todas"
])

wordcloud = WordCloud(
    width=800,
    height=400,
    background_color='white',
    colormap='Blues',
    stopwords=stopwords
).generate(texto)

fig, ax = plt.subplots()
ax.imshow(wordcloud, interpolation='bilinear')
ax.axis("off")
st.pyplot(fig)

# =========================
# RELATÓRIO EM WORD
# =========================
st.divider()
st.subheader("📄 Relatório final em Word")
st.caption(
    "Gera o relatório no modelo do Brasil Participativo com os dados do arquivo enviado. "
    "Revise os textos abaixo antes de gerar."
)

data_ini = df_pordia['Date'].min()
data_fim = df_pordia['Date'].max()

with st.form("form_relatorio"):
    c1, c2 = st.columns(2)
    nome_processo = c1.text_input(
        "Nome do processo",
        placeholder="Ex.: Consulta Pública do Plano Trienal da Política Nacional..."
    )
    mes_ano = c2.text_input(
        "Data de publicação (capa do expediente)",
        value=f"{MESES[data_fim.month - 1].capitalize()} de {data_fim.year}"
    )
    c3, c4 = st.columns(2)
    inicio = c3.date_input("Início do período", value=data_ini.date(), format="DD/MM/YYYY")
    fim = c4.date_input("Fim do período", value=data_fim.date(), format="DD/MM/YYYY")
    url_processo = st.text_input(
        "Link da página do processo",
        placeholder="https://brasilparticipativo.presidencia.gov.br/processes/..."
    )

    nome_ref = nome_processo.strip() or "Nome do processo"
    per_ext = periodo_extenso(inicio, fim)

    texto_intro = st.text_area(
        "Introdução",
        value=texto_introducao_padrao(nome_ref, per_ext),
        height=180,
        help="Separe os parágrafos com uma linha em branco."
    )
    palavras_top = palavras_mais_frequentes(texto, stopwords)
    texto_analise_nuvem = st.text_area(
        "Análise da nuvem de palavras",
        value=texto_nuvem_padrao(palavras_top),
        height=140,
        help="Sugestão automática com as palavras mais frequentes. Edite à vontade."
    )
    texto_consid = st.text_area(
        "Considerações finais",
        value=texto_consideracoes_padrao(nome_ref),
        height=300
    )
    gerar = st.form_submit_button("Gerar relatório")

if gerar:
    if not nome_processo.strip():
        st.warning("Informe o nome do processo para gerar o relatório.")
    else:
        with st.spinner("Montando o relatório..."):
            ctx = montar_contexto(
                nome=nome_processo.strip(),
                mes_ano=mes_ano.strip(),
                url=url_processo.strip(),
                df_comentarios_validos=df_comentarios_validos,
                df_paragrafos=df_por_paragrafo,
                df_pordia=df_pordia,
                df_paisestado=df_paisestado,
                df_dispositivo=df_dispositivo,
                df_duracao=df_duracao,
                imagem_nuvem=imagem_pil(wordcloud.to_image()),
                texto_intro=texto_intro.strip(),
                texto_nuvem=texto_analise_nuvem.strip(),
                texto_consideracoes=texto_consid.strip(),
                ini=inicio,
                fim=fim,
            )
            st.session_state["relatorio_docx"] = gerar_relatorio(
                Path(__file__).parent / "template_relatorio.docx", ctx
            )
            st.session_state["relatorio_nome"] = nome_processo.strip()

if "relatorio_docx" in st.session_state:
    st.success("Relatório pronto.")
    st.download_button(
        "⬇️ Baixar relatório em Word",
        data=st.session_state["relatorio_docx"],
        file_name="relatorio_final.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
