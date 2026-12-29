import re
from datetime import date, datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from . import models as m


class Base(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def _opcao(valor: str, opcoes, campo: str, vazio_ok: bool = True) -> str:
    valor = (valor or "").strip()
    if valor == "" and vazio_ok:
        return ""
    if valor not in opcoes:
        raise ValueError(f"{campo}: opção inválida '{valor}'")
    return valor


class Ref(Base):
    id: int
    nome: str


# ---------------------------------------------------------------- auth / usuários

class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    usuario: "UsuarioOut"


class UsuarioOut(Base):
    id: int
    email: str
    nome: str
    perfil: str
    ativo: bool
    coordenador_id: int | None = None
    coordenador: Ref | None = None
    colaborador_id: int | None = None
    colaborador: Ref | None = None
    trocar_senha: bool = False
    ultimo_acesso: datetime | None = None


class UsuarioIn(BaseModel):
    email: EmailStr
    nome: str = Field(min_length=2, max_length=150)
    perfil: str
    ativo: bool = True
    coordenador_id: int | None = None
    colaborador_id: int | None = None
    senha: str | None = Field(default=None, min_length=8, max_length=128)

    @field_validator("perfil")
    @classmethod
    def _perfil(cls, v):
        return _opcao(v, m.PERFIS, "perfil", vazio_ok=False)

    @field_validator("senha", mode="before")
    @classmethod
    def _senha_vazia(cls, v):
        return v or None

    @model_validator(mode="after")
    def _coord(self):
        if self.perfil == "coordenador" and not self.coordenador_id:
            raise ValueError("Escolha qual coordenador técnico este login representa")
        if self.perfil == "gestor_lote" and not self.coordenador_id:
            raise ValueError("Escolha o coordenador cujas obras formam o lote deste administrador")
        if self.perfil not in ("coordenador", "gestor_lote"):
            self.coordenador_id = None
        if self.perfil == "tecnico" and not self.colaborador_id:
            raise ValueError("Escolha o colaborador (técnico) a quem este login pertence")
        if self.perfil != "tecnico":
            self.colaborador_id = None
        return self


class EfetivoIn(BaseModel):
    efetivo: int | None = Field(default=None, ge=0, le=100000)


class MeusDadosIn(BaseModel):
    """O que o próprio técnico atualiza no cadastro (contato e origem). O resto fica com o coordenador/EFETIVO."""
    telefone_corporativo: str = Field(default="", max_length=30)
    telefone_pessoal: str = Field(default="", max_length=30)
    email_pessoal: str = Field(default="", max_length=200)
    uf_origem: str = Field(default="", max_length=40)
    cidade_origem: str = Field(default="", max_length=100)

    @field_validator("email_pessoal")
    @classmethod
    def _email(cls, v):
        v = (v or "").strip().lower()
        if v and not EMAIL_SIMPLES.match(v):
            raise ValueError("E-mail pessoal inválido")
        return v


class NovidadeVistaIn(BaseModel):
    ativo_id: int
    aba: Literal["pro", "planos", "pendencias"]
    ate: datetime


class AcessosEmLoteIn(BaseModel):
    """Senha padrão informada na tela (não fica no código); cada técnico troca no primeiro acesso."""
    senha: str = Field(min_length=8, max_length=128)
    simular: bool = True


class AcessoTecnicoIn(BaseModel):
    """Login do técnico liberado pelo coordenador na Minha equipe (a senha é obrigatória só ao criar)."""
    email: EmailStr
    senha: str | None = Field(default=None, min_length=8, max_length=128)

    @field_validator("senha", mode="before")
    @classmethod
    def _senha_vazia(cls, v):
        return v or None


class TrocarSenhaIn(BaseModel):
    senha_atual: str
    senha_nova: str = Field(min_length=8, max_length=128)


# ---------------------------------------------------------------- cadastros

EMAIL_SIMPLES = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")


def _lista_emails(valor: str) -> str:
    emails = [e.strip().lower() for e in (valor or "").replace(";", ",").split(",") if e.strip()]
    invalidos = [e for e in emails if not EMAIL_SIMPLES.match(e)]
    if invalidos:
        raise ValueError(f"E-mail inválido: {', '.join(invalidos)}")
    return ", ".join(dict.fromkeys(emails))


class CoordenadorIn(BaseModel):
    nome: str = Field(min_length=2, max_length=150)
    apelido: str = ""
    em_atividade: bool = True
    email: str = Field("", max_length=300)

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        return _lista_emails(v)


class CoordenadorOut(Base):
    id: int
    nome: str
    apelido: str
    em_atividade: bool
    email: str = ""


class AtivoIn(BaseModel):
    nome: str = Field(min_length=2, max_length=150)
    numero: str = ""
    tipo_engenharia: str = ""
    uf: str = ""
    municipio: str = ""
    coordenador_id: int | None = None
    em_uso: bool = True
    codigo: str = Field("", max_length=20)
    numero_contrato: str = Field("", max_length=60)
    tipo_ativo: str = ""
    efetivo: int | None = Field(None, ge=0)
    situacao_obra: str = ""
    situacao_tst: str = ""
    construtora: str = Field("", max_length=200)
    gestor_axia: str = Field("", max_length=200)
    telefone_gestor_axia: str = Field("", max_length=60)
    gestor_fiscalizacao: str = Field("", max_length=200)
    telefone_fiscalizacao: str = Field("", max_length=60)
    tecnico_sst: str = Field("", max_length=300)
    inicio_obra: date | None = None
    energizacao_prevista: date | None = None
    finalizacao_obra: date | None = None
    observacoes: str = ""

    @field_validator("tipo_engenharia")
    @classmethod
    def _tipo(cls, v):
        return _opcao(v, m.TIPOS_ENGENHARIA, "tipo de engenharia")

    @field_validator("uf")
    @classmethod
    def _uf(cls, v):
        return _opcao((v or "").upper(), m.UFS, "UF")

    @field_validator("tipo_ativo")
    @classmethod
    def _tipo_ativo(cls, v):
        return _opcao((v or "").upper(), m.TIPOS_ATIVO, "tipo de ativo")

    @field_validator("situacao_obra")
    @classmethod
    def _sit_obra(cls, v):
        return _opcao(v, m.SITUACOES_OBRA, "situação da obra")

    @field_validator("situacao_tst")
    @classmethod
    def _sit_tst(cls, v):
        return _opcao(v, m.SITUACOES_TST, "situação TST")


class AtivoOut(Base):
    id: int
    nome: str
    numero: str
    tipo_engenharia: str
    uf: str
    municipio: str
    coordenador_id: int | None
    coordenador: Ref | None = None
    em_uso: bool
    codigo: str = ""
    numero_contrato: str = ""
    tipo_ativo: str = ""
    efetivo: int | None = None
    situacao_obra: str = ""
    situacao_tst: str = ""
    construtora: str = ""
    gestor_axia: str = ""
    telefone_gestor_axia: str = ""
    gestor_fiscalizacao: str = ""
    telefone_fiscalizacao: str = ""
    tecnico_sst: str = ""
    inicio_obra: date | None = None
    energizacao_prevista: date | None = None
    finalizacao_obra: date | None = None
    observacoes: str = ""


class ContratadaIn(BaseModel):
    nome: str = Field(min_length=2, max_length=150)


class ContratadaOut(Base):
    id: int
    nome: str


class ColaboradorIn(BaseModel):
    nome: str = Field(min_length=3, max_length=150)
    cpf: str = ""
    matricula: str = ""
    funcao: str = ""
    tipo_engenharia: str = ""
    coordenador_id: int | None = None
    ativo_atual_id: int | None = None
    situacao: str = "MOBILIZADO"
    data_admissao: date | None = None
    data_demissao: date | None = None
    uf_origem: str = ""
    cidade_origem: str = ""
    telefone_corporativo: str = ""
    telefone_pessoal: str = ""
    email_corporativo: str = ""
    email_pessoal: str = ""
    veiculo: str = ""
    hospedagem: str = ""

    @field_validator("tipo_engenharia")
    @classmethod
    def _tipo(cls, v):
        return _opcao(v, m.TIPOS_ENGENHARIA, "tipo de engenharia")

    @field_validator("situacao")
    @classmethod
    def _situacao(cls, v):
        return _opcao(v, m.SITUACOES_COLABORADOR, "situação", vazio_ok=False)

    @field_validator("veiculo")
    @classmethod
    def _veiculo(cls, v):
        return _opcao(v, m.VEICULOS, "veículo")

    @field_validator("hospedagem")
    @classmethod
    def _hospedagem(cls, v):
        return _opcao(v, m.HOSPEDAGENS, "hospedagem")

    @field_validator("cpf")
    @classmethod
    def _cpf(cls, v):
        digitos = "".join(c for c in (v or "") if c.isdigit())
        if not digitos:
            return ""
        if len(digitos) != 11:
            raise ValueError("CPF deve ter 11 dígitos")
        return f"{digitos[:3]}.{digitos[3:6]}.{digitos[6:9]}-{digitos[9:]}"

    @model_validator(mode="after")
    def _datas(self):
        if self.data_admissao and self.data_demissao and self.data_demissao < self.data_admissao:
            raise ValueError("A data de demissão não pode ser anterior à admissão")
        return self


class AtivosExtrasIn(BaseModel):
    ativos_ids: list[int] = Field(max_length=100)


class ColaboradorOut(ColaboradorIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    coordenador: Ref | None = None
    ativo_atual: Ref | None = None
    ativos_extras: list[Ref] = []
    pendencias_cadastro: list[str] = []
    atualizado_em: datetime | None = None


# ---------------------------------------------------------------- movimentações

class MovimentacaoIn(BaseModel):
    colaborador_id: int
    tipo: str
    ativo_id: int | None = None
    ativo_origem_id: int | None = None  # "saiu de": automático pelo lançamento anterior; informe se não houver
    coordenador_id: int | None = None
    data_inicio: date
    data_fim: date | None = None
    observacoes: str = ""

    @field_validator("tipo")
    @classmethod
    def _tipo(cls, v):
        return _opcao(v, m.TIPOS_MOVIMENTACAO, "tipo", vazio_ok=False)

    @model_validator(mode="after")
    def _regras(self):
        if self.data_fim and self.data_fim < self.data_inicio:
            raise ValueError("A data fim não pode ser anterior à data início")
        if self.tipo in m.TIPOS_COM_DESTINO and not self.ativo_id:
            raise ValueError("Informe o ativo / obra de destino")
        if self.tipo in m.TIPOS_COM_PERIODO and not self.data_fim:
            raise ValueError("Informe até quando vai a folga / férias / afastamento (data fim)")
        return self


class MovimentacaoOut(Base):
    id: int
    colaborador_id: int
    colaborador: Ref
    tipo: str
    ativo_id: int | None
    ativo: Ref | None = None
    ativo_origem_id: int | None = None
    ativo_origem: Ref | None = None
    coordenador_id: int | None
    coordenador: Ref | None = None
    data_inicio: date
    data_fim: date | None
    observacoes: str
    criado_em: datetime | None = None
    criado_por_nome: str | None = None


# ---------------------------------------------------------------- fechamento

class FechamentoIn(BaseModel):
    ativo_id: int | None = None
    coordenador_id: int | None = None
    status: str
    inicio: date | None = None
    fim: date | None = None
    veiculo: str = ""
    hospedagem: str = ""
    dias_folga: int = Field(default=0, ge=0, le=31)
    dias_ferias: int = Field(default=0, ge=0, le=31)
    dias_afastado: int = Field(default=0, ge=0, le=31)
    observacao: str = ""

    @field_validator("status")
    @classmethod
    def _status(cls, v):
        return _opcao(v, m.STATUS_FECHAMENTO, "status", vazio_ok=False)

    @field_validator("veiculo")
    @classmethod
    def _veiculo(cls, v):
        return _opcao(v, m.VEICULOS, "veículo")

    @field_validator("hospedagem")
    @classmethod
    def _hospedagem(cls, v):
        return _opcao(v, m.HOSPEDAGENS, "hospedagem")

    @model_validator(mode="after")
    def _datas(self):
        if self.inicio and self.fim and self.fim < self.inicio:
            raise ValueError("A data fim não pode ser anterior ao início")
        return self


class FechamentoOut(FechamentoIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    mes: date
    colaborador_id: int
    colaborador: Ref
    ativo: Ref | None = None
    coordenador: Ref | None = None
    uf: str = ""
    municipio: str = ""
    ativo_numero: str = ""


# ---------------------------------------------------------------- PRO

class RegistroPROIn(BaseModel):
    contratada_id: int
    ativo_id: int
    coordenador_id: int | None = None
    data: date
    atividade: str = Field(min_length=3)
    apr: str = "PENDENTE"
    pex: str = "PENDENTE"
    cr: str = "PENDENTE"
    lista_forum: str = "PENDENTE"
    lista_rpac: str = "PENDENTE"
    forum_aprovacao: str = "PENDENTE"
    observacao: str = ""
    responsavel_acao: str = ""
    proxima_acao: str = ""
    link_evidencia: str = ""
    prazo: date | None = None

    @field_validator("apr", "pex", "cr", "lista_forum", "lista_rpac", "forum_aprovacao")
    @classmethod
    def _doc(cls, v):
        return _opcao(v, m.SITUACOES_DOC, "situação do documento", vazio_ok=False)

    @field_validator("link_evidencia")
    @classmethod
    def _link(cls, v):
        v = (v or "").strip()
        if v and not v.lower().startswith(("http://", "https://")):
            raise ValueError("O link da evidência deve começar com http:// ou https://")
        return v


class RegistroPROOut(RegistroPROIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    contratada: Ref
    ativo: Ref
    coordenador: Ref | None = None
    status_documental: str
    aderencia: float | None
    documentos_em_aberto: list[str]
    prazo_vencido: bool


Token.model_rebuild()


# ---------------------------------------------------------------- pendências

class PendenciaIn(BaseModel):
    titulo: str = Field(min_length=3, max_length=200)
    descricao: str = ""
    coordenador_id: int | None = None
    ativo_id: int | None = None
    prazo: date | None = None


class ResolverPendenciaIn(BaseModel):
    comentario: str = ""


def _utc(v: datetime | None) -> datetime | None:
    return v.replace(tzinfo=timezone.utc) if v is not None and v.tzinfo is None else v


class PendenciaOut(Base):
    id: int
    origem: str
    categoria: str
    titulo: str
    descricao: str
    status: str
    coordenador_id: int | None
    coordenador: Ref | None = None
    ativo_id: int | None
    ativo: Ref | None = None
    colaborador_id: int | None
    colaborador: Ref | None = None
    registro_pro_id: int | None
    prazo: date | None
    aberta_em: datetime
    resolvida_em: datetime | None
    resolvida_por: Ref | None = None
    comentario: str
    notificada_em: datetime | None

    @field_validator("aberta_em", "resolvida_em", "notificada_em")
    @classmethod
    def _fuso(cls, v):
        return _utc(v)


class EnvioEmailOut(Base):
    id: int
    enviado_em: datetime
    coordenador: Ref | None = None
    destinatarios: str
    assunto: str
    qtd_pendencias: int
    sucesso: bool
    erro: str

    @field_validator("enviado_em")
    @classmethod
    def _fuso(cls, v):
        return _utc(v)


class TesteEmailIn(BaseModel):
    email: EmailStr


# ---------------------------------------------------------------- transferências entre equipes

class SolicitacaoTransferenciaIn(BaseModel):
    colaborador_id: int
    ativo_id: int
    tipo: str = "TRANSFERIDO"
    data_inicio: date
    observacoes: str = ""

    @field_validator("tipo")
    @classmethod
    def _tipo(cls, v):
        if v not in m.TIPOS_COM_DESTINO:
            raise ValueError("Transferência entre equipes só para mobilização ou transferência")
        return v


class RespostaTransferenciaIn(BaseModel):
    motivo: str = ""


class SolicitacaoTransferenciaOut(Base):
    id: int
    colaborador_id: int
    colaborador: Ref
    tipo: str
    ativo_id: int
    ativo: Ref
    coordenador_origem_id: int | None
    coordenador_origem: Ref | None = None
    coordenador_destino_id: int | None
    coordenador_destino: Ref | None = None
    data_inicio: date
    observacoes: str
    status: str
    resposta: str
    criado_em: datetime
    respondido_em: datetime | None
    solicitado_por: Ref | None = None
    respondido_por: Ref | None = None
    movimentacao_id: int | None

    @field_validator("criado_em", "respondido_em")
    @classmethod
    def _fuso(cls, v):
        return _utc(v)


# ---------------------------------------------------------------- ocorrências

class OcorrenciaOut(Base):
    id: int
    data: date
    classificacao: str
    tipo_empregado: str
    profissional_axia: str
    contrato: str
    fornecedor: str
    gerencia: str
    divisao: str
    uf: str
    instalacao: str
    instalacao_original: str
    ativo_id: int | None
    coordenador_id: int | None = None
    coordenador: str = ""
    segmento: str
    gravidade: str
    potencial: int | None
    grau_risco: str
    descricao: str
    compromisso_vida: str
    dias_perdidos: int | None
    dias_debitados: int | None
    reabilitado: str
    agente_causador: str
    envolvido: str


# ---------------------------------------------------------------- programação (cronograma / folgas e férias)

class ProgramacaoPeriodo(BaseModel):
    colaborador_id: int
    data_inicio: date
    data_fim: date

    @model_validator(mode="after")
    def _periodo(self):
        if self.data_fim < self.data_inicio:
            raise ValueError("A data fim não pode ser anterior à data de início.")
        if (self.data_fim - self.data_inicio).days > 366:
            raise ValueError("Programe no máximo um ano por vez.")
        return self


class ProgramacaoIn(ProgramacaoPeriodo):
    tipo: str
    ativo_id: int | None = None
    coordenador_id: int | None = None  # equipe interna: de qual coordenador é a programação
    observacoes: str = ""

    @field_validator("tipo")
    @classmethod
    def _tipo(cls, v):
        return _opcao(v, m.TIPOS_PROGRAMACAO, "tipo", vazio_ok=False)

    @model_validator(mode="after")
    def _regras(self):
        if self.tipo == "OBRA" and not self.ativo_id:
            raise ValueError("Informe o ativo / obra onde o técnico estará mobilizado.")
        if self.tipo != "OBRA":
            self.ativo_id = None
        self.observacoes = self.observacoes.strip()
        return self


class ProgramacaoOut(Base):
    id: int
    colaborador_id: int
    colaborador: Ref
    coordenador_id: int | None
    coordenador: Ref | None = None
    tipo: str
    ativo_id: int | None
    ativo: Ref | None = None
    data_inicio: date
    data_fim: date
    observacoes: str
    atualizado_em: datetime | None = None
    atualizado_por_nome: str | None = None
    confirmacao: str = ""
    confirmacao_comentario: str = ""
    confirmado_em: datetime | None = None
    confirmado_por_nome: str | None = None
    cobranca: str = ""  # CONFIRMAR / ATUALIZAR: o coordenador ainda precisa responder
    movimentacao_id: int | None = None  # lançada em Movimentações (fechamento mensal)
    aviso: str = ""  # ex.: não lançou em Movimentações porque o mês já foi fechado


class ConfirmacaoIn(BaseModel):
    """Resposta do coordenador: o técnico saiu mesmo de folga/férias no dia programado?"""
    saiu: bool
    comentario: str = ""
    # não saiu: já pode informar a nova data (senão fica a pendência pedindo a atualização)
    nova_data_inicio: date | None = None
    nova_data_fim: date | None = None

    @model_validator(mode="after")
    def _datas(self):
        self.comentario = self.comentario.strip()
        if self.saiu:
            self.nova_data_inicio = self.nova_data_fim = None
        elif bool(self.nova_data_inicio) != bool(self.nova_data_fim):
            raise ValueError("Informe o início e o fim da nova data.")
        elif self.nova_data_fim and self.nova_data_fim < self.nova_data_inicio:
            raise ValueError("A data fim não pode ser anterior à data de início.")
        return self


# ---------------------------------------------------------------- agenda do coordenador (cronograma de visitas)

class AgendaPeriodo(BaseModel):
    coordenador_id: int | None = None  # equipe interna escolhe; o login de coordenador usa sempre o próprio
    data_inicio: date
    data_fim: date
    ativo_id: int | None = None  # em /limpar: só as visitas deste ativo

    @model_validator(mode="after")
    def _periodo(self):
        if self.data_fim < self.data_inicio:
            raise ValueError("A data fim não pode ser anterior à data de início.")
        if (self.data_fim - self.data_inicio).days > 366:
            raise ValueError("Programe no máximo um ano por vez.")
        return self


class AgendaIn(AgendaPeriodo):
    tipo: str
    observacoes: str = ""

    @field_validator("tipo")
    @classmethod
    def _tipo(cls, v):
        return _opcao(v, m.TIPOS_AGENDA, "tipo", vazio_ok=False)

    @model_validator(mode="after")
    def _regras(self):
        if self.tipo == "VISITA" and not self.ativo_id:
            raise ValueError("Informe o ativo que será visitado.")
        if self.tipo != "VISITA":
            self.ativo_id = None
        self.observacoes = self.observacoes.strip()
        return self


class AgendaOut(Base):
    id: int
    coordenador_id: int
    coordenador: Ref
    tipo: str
    ativo_id: int | None
    ativo: Ref | None = None
    data_inicio: date
    data_fim: date
    observacoes: str
    atualizado_por_nome: str | None = None
