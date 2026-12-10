-- Esquema do banco local (SQLite): tradução de db/schema.sql, com os mesmos nomes de tabelas e colunas.
-- Aplicado por hdb.banco_sqlite.BancoSQLite quando o arquivo é novo. Idempotente.
--
-- Tradução: bigint identity -> integer primary key autoincrement; timestamptz -> texto ISO 8601
-- (preenchido pelo relógio do Python, com o `default` só como reserva); boolean -> BOOLEAN (0/1);
-- text[] e jsonb -> JSON em texto; tsvector -> tabelas FTS5 mantidas por triggers; funções SQL -> métodos Python.
-- Sem RLS nem grants: o arquivo é de uma pessoa só.

create table if not exists esquema_versao (versao int not null);
insert into esquema_versao (versao) select 2 where not exists (select 1 from esquema_versao);

create table if not exists acervos (
    bib           text primary key,
    nome          text,
    criado_em     text not null default (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    ano_inicio    smallint,
    ano_fim       smallint,
    total_paginas int
);

create table if not exists paginas (
    id            integer primary key autoincrement,
    bib           text not null references acervos (bib),
    pagina_fisica int  not null,
    ano           smallint,
    edicao        text,
    pagina        text,
    link          text,
    status        text not null default 'pendente'
                  check (status in ('pendente', 'reservada', 'ok', 'erro')),
    tentativas    int  not null default 0,
    ultimo_erro   text,
    etapa_erro    text,  -- etapa da última falha; só falha de captura volta para a fila
    reservada_por text,
    reservada_em  text,
    largura       int,
    altura        int,
    bytes         int,
    capturada_em  text,
    criado_em     text not null default (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    atualizado_em text not null default (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    unique (bib, pagina_fisica)
);
create index if not exists paginas_fila_idx on paginas (status, bib, pagina_fisica);

create table if not exists ocorrencias (
    id          integer primary key autoincrement,
    pagina_id   integer not null references paginas (id),
    bib         text    not null,
    termo       text    not null,
    posicao     int     not null,
    total       int,
    coletada_em text not null default (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    unique (bib, termo, posicao)  -- retomada da busca
);
create index if not exists ocorrencias_pagina_idx on ocorrencias (pagina_id);
create index if not exists ocorrencias_termo_idx on ocorrencias (termo);

create table if not exists textos_ocr (
    id        integer primary key autoincrement,
    pagina_id integer not null references paginas (id),
    motor     text    not null,
    texto     text    not null,
    confianca real,
    colunas   smallint,
    segundos  real,
    criado_em text not null default (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    unique (pagina_id, motor)
);

create table if not exists tentativas (
    id        integer primary key autoincrement,
    pagina_id integer not null references paginas (id),
    quem      text,
    quando    text not null default (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    status    text not null check (status in ('ok', 'erro')),
    etapa     text not null check (etapa in ('captura', 'ocr', 'banco')),
    segundos  real,
    captchas  int not null default 0,
    erro      text
);
create index if not exists tentativas_pagina_idx on tentativas (pagina_id);

-- Anúncios separados de cada página por heurística (hdb.layout + hdb.anuncios), por versão da segmentação.
create table if not exists anuncios (
    id          integer primary key autoincrement,
    pagina_id   integer not null references paginas (id),
    versao      text    not null,
    ordem       int     not null,  -- ordem de leitura na página, a partir de 1
    coluna      smallint,          -- a partir de 1, da esquerda para a direita
    titulo      text,
    abertura    text,              -- palavra de abertura reconhecida ("VENDE-SE"), se houver
    texto_bruto text,
    texto       text,
    confianca   real,
    x0          int,
    y0          int,
    x1          int,
    y1          int,
    n_linhas    int,
    largo       boolean,           -- algum segmento cruza colunas
    criado_em   text not null default (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    unique (pagina_id, versao, ordem)
);
create index if not exists anuncios_pagina_idx on anuncios (pagina_id);
create index if not exists anuncios_versao_idx on anuncios (versao);

-- Busca de texto (no lugar das colunas tsvector): FTS5 sem acento e sem diferença de maiúsculas,
-- com o conteúdo na própria tabela (content=) e triggers que mantêm o índice.
create virtual table if not exists anuncios_fts using fts5(
    texto, content='anuncios', content_rowid='id', tokenize='unicode61 remove_diacritics 2');

create trigger if not exists anuncios_fts_ai after insert on anuncios begin
    insert into anuncios_fts (rowid, texto) values (new.id, new.texto);
end;
create trigger if not exists anuncios_fts_ad after delete on anuncios begin
    insert into anuncios_fts (anuncios_fts, rowid, texto) values ('delete', old.id, old.texto);
end;
create trigger if not exists anuncios_fts_au after update of texto on anuncios begin
    insert into anuncios_fts (anuncios_fts, rowid, texto) values ('delete', old.id, old.texto);
    insert into anuncios_fts (rowid, texto) values (new.id, new.texto);
end;

create virtual table if not exists textos_fts using fts5(
    texto, content='textos_ocr', content_rowid='id', tokenize='unicode61 remove_diacritics 2');

create trigger if not exists textos_fts_ai after insert on textos_ocr begin
    insert into textos_fts (rowid, texto) values (new.id, new.texto);
end;
create trigger if not exists textos_fts_ad after delete on textos_ocr begin
    insert into textos_fts (textos_fts, rowid, texto) values ('delete', old.id, old.texto);
end;
create trigger if not exists textos_fts_au after update of texto on textos_ocr begin
    insert into textos_fts (textos_fts, rowid, texto) values ('delete', old.id, old.texto);
    insert into textos_fts (rowid, texto) values (new.id, new.texto);
end;

-- Texto atual de cada página = a leitura mais recente (criado_em), qualquer que seja o motor.
create view if not exists textos_atuais as
    select id, pagina_id, motor, texto, confianca, colunas, segundos, criado_em
    from (select t.*, row_number() over (partition by t.pagina_id order by t.criado_em desc, t.id desc) as rn
          from textos_ocr t)
    where rn = 1;

-- Lista de periódicos da tela de busca (estado + período).
create table if not exists acervos_periodos (
    id            integer primary key autoincrement,
    local         text not null,
    periodo       text not null,
    posicao       int  not null,
    nome_lista    text,
    bib           text references acervos (bib),
    erro          text,
    descoberto_em text not null default (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    unique (local, periodo, posicao)
);
create index if not exists acervos_periodos_bib_idx on acervos_periodos (bib);

-- Em quantas páginas do acervo inteiro o termo aparece.
create table if not exists contagens (
    id         integer primary key autoincrement,
    bib        text not null references acervos (bib),
    termo      text not null,
    paginas    int  not null,
    contado_em text not null default (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    unique (bib, termo)
);

-- Ranking de cada (local, período, termo). Sem regexp no SQLite: os anos saem do período no formato
-- "1850 - 1859" (quatro dígitos no começo e no fim); outro formato deixa `cobre_mais_que_a_decada` nulo.
create view if not exists panorama as
    select x.local, x.periodo, x.posicao, x.nome_lista, x.bib, x.nome, x.ano_inicio, x.ano_fim,
           x.total_paginas, x.termo, x.paginas, x.percentual,
           case when x.ano_inicio is null or x.ano_fim is null or x.inicio is null then null
                else (x.ano_inicio < x.inicio or x.ano_fim > x.fim) end as cobre_mais_que_a_decada
    from (select ap.local, ap.periodo, ap.posicao, ap.nome_lista, ap.bib, a.nome,
                 a.ano_inicio, a.ano_fim, a.total_paginas, c.termo, c.paginas,
                 c.paginas * 1.0 / nullif(a.total_paginas, 0) as percentual,
                 case when ap.periodo glob '[0-9][0-9][0-9][0-9]*[0-9][0-9][0-9][0-9]'
                           and ap.periodo not glob '[0-9][0-9][0-9][0-9][0-9]*'
                      then cast(substr(ap.periodo, 1, 4) as integer) end as inicio,
                 case when ap.periodo glob '[0-9][0-9][0-9][0-9]*[0-9][0-9][0-9][0-9]'
                           and ap.periodo not glob '[0-9][0-9][0-9][0-9][0-9]*'
                      then cast(substr(ap.periodo, -4) as integer) end as fim
          from acervos_periodos ap
          join acervos a on a.bib = ap.bib
          join contagens c on c.bib = ap.bib) x;

-- Classificação e campos extraídos de cada anúncio, por versão da extração (c1, c2...).
create table if not exists anuncio_campos (
    anuncio_id integer not null references anuncios (id) on delete cascade,
    versao     text    not null,
    tipo       text,     -- fuga, venda, compra, aluguel, aluguel_incerto, ama_de_leite, outro
    procura    boolean,  -- quem anuncia quer obter alguém (COMPRA-SE, PRECISA-SE)
    sexo       text,     -- m, f, ambos
    idade_min  smallint,
    idade_max  smallint,
    nacoes     json,     -- lista de textos
    cores      json,
    condicao   text,     -- escravizado, forro, livre, desconhecida
    nomes      json,
    oficios    json,
    recompensa boolean,
    valor      text,
    endereco   text,
    evidencias json,     -- campo -> trecho do texto que o justificou
    criado_em  text not null default (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    primary key (anuncio_id, versao)
);
create index if not exists anuncio_campos_tipo_idx on anuncio_campos (tipo);
create index if not exists anuncio_campos_sexo_idx on anuncio_campos (sexo);

-- Anúncio + página + acervo + campos. LEFT JOIN: anúncio sem campos aparece com as colunas c_* nulas; cada
-- anúncio tem uma linha por versão de campos (filtre por c_versao). periodo_legal é por ANO (1831, 1850 e 1871
-- abrem o período seguinte; 1888 ainda é o terceiro).
create view if not exists anuncios_completos as
    select a.id, a.versao, a.ordem, a.coluna, a.titulo, a.abertura, a.texto, a.confianca, a.largo,
           p.bib, p.pagina_fisica, p.ano, p.edicao, p.pagina, p.link, ac.nome as acervo,
           case when p.ano is null then null
                when p.ano < 1831 then 'antes de 1831'
                when p.ano < 1850 then '1831–1850 (Feijó → Eusébio)'
                when p.ano < 1871 then '1850–1871 (Eusébio → Ventre Livre)'
                when p.ano <= 1888 then '1871–1888 (Ventre Livre → Áurea)'
                else 'depois de 1888' end as periodo_legal,
           c.versao as c_versao, c.tipo as c_tipo, c.procura as c_procura, c.sexo as c_sexo,
           c.idade_min as c_idade_min, c.idade_max as c_idade_max, c.nacoes as c_nacoes, c.cores as c_cores,
           c.condicao as c_condicao, c.nomes as c_nomes, c.oficios as c_oficios,
           c.recompensa as c_recompensa, c.valor as c_valor, c.endereco as c_endereco,
           c.evidencias as c_evidencias, c.criado_em as c_criado_em
    from anuncios a
    join paginas p on p.id = a.pagina_id
    left join acervos ac on ac.bib = p.bib
    left join anuncio_campos c on c.anuncio_id = a.id;

-- Texto padronizado (minúsculas, grafia atual, sem números e palavras vazias) ao lado do original, por versão.
create table if not exists anuncio_corpus (
    anuncio_id   integer not null references anuncios (id) on delete cascade,
    versao       text    not null,
    texto_padrao text,
    n_palavras   int,
    criado_em    text not null default (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    primary key (anuncio_id, versao)
);

-- Modelagem de tópicos (LDA).
create table if not exists topico_modelos (
    versao        text primary key,
    versao_corpus text,
    n_topicos     int,
    semente       int,
    n_docs        int,
    n_vocab       int,
    perplexidade  double precision,
    criado_em     text not null default (strftime('%Y-%m-%d %H:%M:%S', 'now'))
);

create table if not exists topico_palavras (
    versao  text    not null references topico_modelos (versao) on delete cascade,
    topico  int     not null,
    palavra text    not null,
    peso    double precision,
    primary key (versao, topico, palavra)
);

create table if not exists anuncio_topicos (
    anuncio_id integer not null references anuncios (id) on delete cascade,
    versao     text    not null references topico_modelos (versao) on delete cascade,
    topico     int     not null,
    proporcao  real,
    primary key (anuncio_id, versao, topico)
);

-- Por modelo, período legal e tópico: proporção média e nº de anúncios.
create view if not exists topicos_por_periodo as
    select t.versao, a.periodo_legal, t.topico,
           avg(t.proporcao) as proporcao_media, count(distinct t.anuncio_id) as n_anuncios
    from anuncio_topicos t
    join (select id, periodo_legal
          from (select id, periodo_legal,
                       row_number() over (partition by id order by c_criado_em desc nulls last) as rn
                from anuncios_completos)  -- uma linha por anúncio (várias versões de campos)
          where rn = 1) a on a.id = t.anuncio_id
    group by t.versao, a.periodo_legal, t.topico;

-- Palavras do OCR com posição, para segmentar anúncios sem a imagem.
create table if not exists paginas_palavras (
    pagina_id   integer primary key references paginas (id) on delete cascade,
    largura     int,
    altura      int,
    palavras_gz text,  -- JSON compacto da lista de palavras (t,x,y,w,h,c,b,p,l) em zlib + base64
    n_palavras  int,
    criado_em   text not null default (strftime('%Y-%m-%d %H:%M:%S', 'now'))
);

-- Versão 2: marcas d'água da sincronização com o Supabase (hdb.sync). Uma por tabela e direção
-- ("enviar" ou "baixar"): a maior data de criação/atualização já copiada.
create table if not exists sync_estado (
    tabela        text not null,
    direcao       text not null,
    marca         text,
    atualizado_em text not null default (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    primary key (tabela, direcao)
);

update esquema_versao set versao = 2 where versao < 2;

-- Versão 3: rótulos do grupo (conferência às cegas do que o código extrai). Uma linha por
-- (anúncio, campo, quem); `valor` é JSON (bool, texto, lista, número, par [min, max] ou null).
create table if not exists conferencias (
    id         integer primary key autoincrement,
    anuncio_id integer not null references anuncios (id) on delete cascade,
    campo      text    not null,
    valor      json,
    quem       text    not null,
    criado_em  text    not null default (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    unique (anuncio_id, campo, quem)
);
create index if not exists conferencias_quem_idx on conferencias (quem);
create index if not exists conferencias_campo_idx on conferencias (campo);

update esquema_versao set versao = 3 where versao < 3;
