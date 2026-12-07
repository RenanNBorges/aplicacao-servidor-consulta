CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

DROP VIEW IF EXISTS servidores_busca;
DROP TABLE IF EXISTS aposentados CASCADE;
DROP TABLE IF EXISTS cargos CASCADE;

CREATE TABLE IF NOT EXISTS pessoas (
    id BIGSERIAL PRIMARY KEY,
    cpf TEXT NOT NULL,
    nome TEXT NOT NULL,
    UNIQUE (cpf, nome)
);

CREATE TABLE IF NOT EXISTS orgaos (
    id BIGSERIAL PRIMARY KEY,
    nome TEXT NOT NULL UNIQUE,
    sigla TEXT,
    codigo_orgao_superior TEXT
);

CREATE TABLE IF NOT EXISTS cargos (
    id BIGSERIAL PRIMARY KEY,
    codigo_carreira TEXT,
    descricao TEXT NOT NULL,
    UNIQUE (codigo_carreira, descricao)
);

CREATE TABLE IF NOT EXISTS vinculos (
    id BIGSERIAL PRIMARY KEY,
    pessoa_id BIGINT NOT NULL REFERENCES pessoas (id),
    orgao_id BIGINT REFERENCES orgaos (id),
    cargo_id BIGINT REFERENCES cargos (id),
    situacao TEXT NOT NULL CHECK (situacao IN ('ativo', 'aposentado')),
    matricula TEXT,
    uf TEXT,
    classe TEXT,
    padrao TEXT,
    referencia TEXT,
    nivel TEXT,
    UNIQUE (pessoa_id, orgao_id, cargo_id, situacao, matricula)
);

CREATE TABLE IF NOT EXISTS remuneracoes (
    id BIGSERIAL PRIMARY KEY,
    vinculo_id BIGINT NOT NULL REFERENCES vinculos (id) ON DELETE CASCADE,
    mes_referencia DATE NOT NULL,
    valor NUMERIC(12, 2),
    UNIQUE (vinculo_id, mes_referencia)
);

CREATE TABLE IF NOT EXISTS aposentadorias (
    vinculo_id BIGINT PRIMARY KEY REFERENCES vinculos (id) ON DELETE CASCADE,
    tipo_aposentadoria TEXT,
    fundamentacao_inatividade TEXT,
    diploma_legal TEXT,
    data_publicacao_diploma_legal DATE,
    ocorrencia_ingresso_servico_publico TEXT,
    data_ingresso_servico_publico DATE
);

CREATE OR REPLACE VIEW servidores_busca AS
SELECT
    p.nome AS nome,
    p.cpf AS cpf,
    c.descricao AS cargo,
    v.uf AS uf,
    o.nome AS orgao,
    r.valor AS remuneracao,
    CASE WHEN v.situacao = 'ativo' THEN 'cargos'::TEXT ELSE 'aposentados'::TEXT END AS fonte,
    r.mes_referencia AS mes_referencia
FROM remuneracoes r
JOIN vinculos v ON v.id = r.vinculo_id
JOIN pessoas p ON p.id = v.pessoa_id
LEFT JOIN orgaos o ON o.id = v.orgao_id
LEFT JOIN cargos c ON c.id = v.cargo_id;

CREATE INDEX IF NOT EXISTS idx_pessoas_nome_trgm
    ON pessoas USING GIN (nome gin_trgm_ops);

CREATE INDEX IF NOT EXISTS idx_cargos_descricao_trgm
    ON cargos USING GIN (descricao gin_trgm_ops);

CREATE INDEX IF NOT EXISTS idx_orgaos_nome_trgm
    ON orgaos USING GIN (nome gin_trgm_ops);

CREATE INDEX IF NOT EXISTS idx_vinculos_pessoa
    ON vinculos (pessoa_id);

CREATE INDEX IF NOT EXISTS idx_vinculos_orgao
    ON vinculos (orgao_id);

CREATE INDEX IF NOT EXISTS idx_vinculos_cargo
    ON vinculos (cargo_id);

CREATE INDEX IF NOT EXISTS idx_remuneracoes_vinculo_mes
    ON remuneracoes (vinculo_id, mes_referencia);

CREATE INDEX IF NOT EXISTS idx_remuneracoes_mes
    ON remuneracoes (mes_referencia);
