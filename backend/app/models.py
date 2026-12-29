"""Tabelas do sistema.

Um cadastro único (coordenadores, ativos, contratadas, colaboradores) alimenta
os três controles que antes eram planilhas separadas:
  - Movimentações (o lançamento diário)
  - Fechamento mensal (faturamento, veículos e hospedagem)
  - Registros de PRO (evidências documentais)
"""
from calendar import monthrange
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

# ---------------------------------------------------------------- opções (listas)
# código gravado no banco -> rótulo exibido na tela

PERFIS = {
    "admin": "Administrador",
    "editor": "Editor (alimenta tudo)",
    "coordenador": "Coordenador (só movimentações da sua equipe)",
    "gestor_lote": "Administrador de lote (gestão completa das obras de um coordenador)",
    "leitura": "Somente leitura",
    "tecnico": "Técnico SST (vê só a obra em que está mobilizado)",
}
PERFIS_INTERNOS = {"admin", "editor", "leitura"}  # veem todas as áreas

TIPOS_ENGENHARIA = {
    "TRANSMISSAO": "Transmissão",
    "GERACAO": "Geração",
    "PROJETOS": "Projetos Estratégicos",
}

UFS = ["AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE", "AC", "AM", "AP", "DF", "ES",
       "GO", "MG", "MS", "MT", "PA", "PR", "RJ", "RO", "RR", "RS", "SC", "SP", "TO"]

VEICULOS = {
    "V0": "V0 - Não tem",
    "V1": "V1 - Leve (Mob e Kwid)",
    "V2": "V2 - 4x4",
    "V3": "V3 - SUV",
    "V4": "V4 - Sedan (Argo/Onix)",
}

HOSPEDAGENS = {
    "H0": "H0 - Local",
    "H1": "H1 - Hotel eventualmente",
    "H2": "H2 - Hotel permanente",
}

SITUACOES_COLABORADOR = {
    "MOBILIZADO": "Mobilizado",
    "FOLGA": "Em folga",
    "FERIAS": "Em férias",
    "AFASTADO": "Afastado",
    "DESMOBILIZADO": "Desmobilizado",
}

TIPOS_MOVIMENTACAO = {
    "MOBILIZADO": "Mobilização",
    "MOBILIZADO_OBRA": "Mobilizado na obra",
    "TRANSFERIDO": "Transferência",
    "FOLGA": "Folga",
    "RETORNO_FOLGA": "Retorno de folga",
    "FERIAS": "Férias",
    "AFASTADO": "Afastamento",
    "DESMOBILIZADO": "Desmobilização",
    "PENDENTE": "Pendente",
}
# programação antecipada (cronograma do coordenador): o planejado, separado do realizado (movimentações)
TIPOS_PROGRAMACAO = {
    "OBRA": "Mobilizado na obra",
    "FOLGA": "Folga",
    "FERIAS": "Férias",
    "TREINAMENTO": "Treinamento / curso",
    "DESLOCAMENTO": "Deslocamento / viagem",
    "AFASTADO": "Afastamento",
    "OUTRO": "Outro",
}
TIPOS_PROGRAMACAO_FOLGA = {"FOLGA", "FERIAS"}  # aba Folga / Férias
# agenda do coordenador (Cronograma de visitas): visita aos ativos dele ou onde mais estará no dia
TIPOS_AGENDA = {
    "VISITA": "Visita ao ativo",
    "ESCRITORIO": "Escritório / home office",
    "DESLOCAMENTO": "Deslocamento / viagem",
    "TREINAMENTO": "Treinamento / reunião",
    "FOLGA": "Folga",
    "FERIAS": "Férias",
    "OUTRO": "Outro",
}

# no dia em que a folga/férias programada começa, o coordenador confirma se o técnico saiu mesmo
CONFIRMACOES_PROGRAMACAO = {"": "Aguardando", "CONFIRMADA": "Saiu (confirmado)", "NAO_SAIU": "Não saiu"}

TIPOS_COM_PERIODO = {"FOLGA", "FERIAS", "AFASTADO"}          # exigem data fim e contam dias
TIPOS_COM_DESTINO = {"MOBILIZADO", "MOBILIZADO_OBRA", "TRANSFERIDO"}  # exigem ativo de destino

STATUS_FECHAMENTO = {
    "MOBILIZADO_OBRA": "Mobilizado na obra",
    "FOLGA": "Folga",
    "FERIAS": "Férias",
    "AFASTADO": "Afastado",
    "TRANSFERIDO": "Transferido",
    "DESMOBILIZADO": "Desmobilizado",
    "PENDENTE": "Pendente",
}

SITUACOES_OBRA = {
    "EM_ANDAMENTO": "Em andamento",
    "RETIRADA_PENDENCIA": "Retirada de pendência",
    "PARALISADA": "Paralisada",
    "A_INICIAR": "A iniciar",
    "FINALIZADO": "Finalizado",
}

# obras que não entram no cronograma de visitas (além das fora de uso)
SITUACOES_FORA_CRONOGRAMA = {"FINALIZADO", "A_INICIAR"}

SITUACOES_TST = {"MOBILIZADO": "Mobilizado", "DESMOBILIZADO": "Desmobilizado"}

TIPOS_ATIVO = {
    "SE": "Subestação",
    "LT": "Linha de transmissão",
    "UHE": "Usina hidrelétrica",
    "UFV": "Usina fotovoltaica",
    "EOL": "Eólica",
    "EEG": "Estação / torres anemométricas",
}

CATEGORIAS_PENDENCIA = {
    "ATIVO_FORA_MATRIZ": "Ativo fora da Matriz",
    "ATIVO_DATAS": "Datas da obra",
    "ATIVO_SEM_CIDADE": "Ativo sem cidade",
    "ATIVO_SEM_COORDENADOR": "Ativo sem coordenador",
    "COLABORADOR_CADASTRO": "Cadastro de colaborador",
    "PRO_DOCUMENTOS": "Evidências PRO",
    "PRO_APROVAR": "Documento PRO a aprovar",
    "PLANO_APROVAR": "Plano de ação a aprovar",
    "TRANSFERENCIA": "Transferência a aprovar",
    "FOLGA_CONFIRMAR": "Confirmar saída (folga/férias)",
    "FOLGA_ATUALIZAR": "Atualizar folga/férias",
    "MANUAL": "Lançada manualmente",
}

STATUS_TRANSFERENCIA = {
    "PENDENTE": "Aguardando aprovação",
    "APROVADA": "Aprovada",
    "RECUSADA": "Recusada",
    "CANCELADA": "Cancelada",
}

STATUS_PENDENCIA = {"ABERTA": "Em aberto", "RESOLVIDA": "Resolvida", "IGNORADA": "Justificada"}

SITUACOES_DOC = {"OK": "OK", "PENDENTE": "Pendente", "A_VALIDAR": "A validar", "NA": "N/A"}

APROVACAO_PRO = {"AGUARDANDO": "Aguardando o coordenador", "APROVADO": "Aprovado", "REPROVADO": "Recusado"}

DOCUMENTOS_PRO = {
    "apr": "APR",
    "pex": "PEX",
    "cr": "CR",
    "lista_forum": "Lista do fórum",
    "lista_rpac": "Lista RPAC",
    "forum_aprovacao": "Fórum de aprovação",
}


def agora():
    return datetime.now(timezone.utc)


class Auditoria:
    """Quem criou/alterou cada registro — importante com vários usuários."""

    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)
    criado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    atualizado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))


# ---------------------------------------------------------------- usuários

class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    nome: Mapped[str] = mapped_column(String(150))
    senha_hash: Mapped[str] = mapped_column(String(200))
    perfil: Mapped[str] = mapped_column(String(20), default="leitura")
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    # obrigatório quando perfil é "coordenador" ou "gestor_lote": define qual equipe/lote ele enxerga
    coordenador_id: Mapped[int | None] = mapped_column(
        ForeignKey("coordenadores.id", ondelete="SET NULL", use_alter=True))
    # obrigatório quando perfil é "tecnico": o cadastro do colaborador; a obra que ele vê é a obra atual dele
    colaborador_id: Mapped[int | None] = mapped_column(
        ForeignKey("colaboradores.id", ondelete="SET NULL", use_alter=True))
    # senha provisória (criada por outra pessoa): a tela pede a troca no primeiro acesso
    trocar_senha: Mapped[bool] = mapped_column(Boolean, default=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    ultimo_acesso: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    coordenador: Mapped["Coordenador | None"] = relationship(foreign_keys=[coordenador_id])
    colaborador: Mapped["Colaborador | None"] = relationship(foreign_keys=[colaborador_id])

    @property
    def eh_tecnico(self) -> bool:
        return self.perfil == "tecnico"

    @property
    def eh_coordenador(self) -> bool:
        """Login recortado nas obras de um coordenador (o próprio coordenador ou o administrador do lote)."""
        return self.perfil in ("coordenador", "gestor_lote")

    @property
    def eh_gestor_lote(self) -> bool:
        return self.perfil == "gestor_lote"


# ---------------------------------------------------------------- cadastros

class Coordenador(Auditoria, Base):
    __tablename__ = "coordenadores"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(150))
    chave: Mapped[str] = mapped_column(String(200), unique=True)
    apelido: Mapped[str] = mapped_column(String(80), default="")
    em_atividade: Mapped[bool] = mapped_column(Boolean, default=True)
    # recebe os avisos de pendências (pode ter mais de um, separados por vírgula)
    email: Mapped[str] = mapped_column(String(300), default="")


class Ativo(Auditoria, Base):
    __tablename__ = "ativos"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(150))
    chave: Mapped[str] = mapped_column(String(200), unique=True)
    numero: Mapped[str] = mapped_column(String(20), default="")
    tipo_engenharia: Mapped[str] = mapped_column(String(20), default="")
    uf: Mapped[str] = mapped_column(String(2), default="")
    municipio: Mapped[str] = mapped_column(String(100), default="")
    # engenheiro SST responsável pela obra (na Matriz de ativos) = coordenador técnico
    coordenador_id: Mapped[int | None] = mapped_column(ForeignKey("coordenadores.id", ondelete="SET NULL"))
    em_uso: Mapped[bool] = mapped_column(Boolean, default=True)
    # campos da planilha "Gestao Ativos" (aba Matriz)
    codigo: Mapped[str] = mapped_column(String(20), default="")  # ID do registro na Matriz (AX-001); uso interno
    # preenchido pelos coordenadores no sistema; a planilha não mexe
    numero_contrato: Mapped[str] = mapped_column(String(60), default="")
    tipo_ativo: Mapped[str] = mapped_column(String(10), default="")
    efetivo: Mapped[int | None] = mapped_column(Integer)
    situacao_obra: Mapped[str] = mapped_column(String(20), default="")
    situacao_tst: Mapped[str] = mapped_column(String(20), default="")
    construtora: Mapped[str] = mapped_column(String(200), default="")
    gestor_axia: Mapped[str] = mapped_column(String(200), default="")
    telefone_gestor_axia: Mapped[str] = mapped_column(String(60), default="")
    gestor_fiscalizacao: Mapped[str] = mapped_column(String(200), default="")
    telefone_fiscalizacao: Mapped[str] = mapped_column(String(60), default="")
    tecnico_sst: Mapped[str] = mapped_column(String(300), default="")
    inicio_obra: Mapped[date | None] = mapped_column(Date)
    energizacao_prevista: Mapped[date | None] = mapped_column(Date)
    finalizacao_obra: Mapped[date | None] = mapped_column(Date)
    observacoes: Mapped[str] = mapped_column(Text, default="")

    coordenador: Mapped[Coordenador | None] = relationship()

    @property
    def em_andamento(self) -> bool:
        """Obra ativa para o cronograma de visitas: em uso, nem finalizada nem a iniciar."""
        return self.em_uso and self.situacao_obra not in SITUACOES_FORA_CRONOGRAMA


class Contratada(Auditoria, Base):
    __tablename__ = "contratadas"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(150))
    chave: Mapped[str] = mapped_column(String(200), unique=True)


class Colaborador(Auditoria, Base):
    __tablename__ = "colaboradores"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(150))
    chave: Mapped[str] = mapped_column(String(200), unique=True)
    cpf: Mapped[str] = mapped_column(String(14), default="")
    matricula: Mapped[str] = mapped_column(String(20), default="")
    funcao: Mapped[str] = mapped_column(String(80), default="")
    tipo_engenharia: Mapped[str] = mapped_column(String(20), default="")
    coordenador_id: Mapped[int | None] = mapped_column(ForeignKey("coordenadores.id", ondelete="SET NULL"))
    ativo_atual_id: Mapped[int | None] = mapped_column(ForeignKey("ativos.id", ondelete="SET NULL"))
    situacao: Mapped[str] = mapped_column(String(20), default="MOBILIZADO")
    data_admissao: Mapped[date | None] = mapped_column(Date)
    data_demissao: Mapped[date | None] = mapped_column(Date)
    uf_origem: Mapped[str] = mapped_column(String(40), default="")
    cidade_origem: Mapped[str] = mapped_column(String(100), default="")
    telefone_corporativo: Mapped[str] = mapped_column(String(30), default="")
    telefone_pessoal: Mapped[str] = mapped_column(String(30), default="")
    email_corporativo: Mapped[str] = mapped_column(String(200), default="")
    email_pessoal: Mapped[str] = mapped_column(String(200), default="")
    veiculo: Mapped[str] = mapped_column(String(2), default="")
    hospedagem: Mapped[str] = mapped_column(String(2), default="")

    coordenador: Mapped[Coordenador | None] = relationship()
    ativo_atual: Mapped[Ativo | None] = relationship()
    vinculos: Mapped[list["ColaboradorAtivo"]] = relationship(cascade="all, delete-orphan", lazy="selectin")

    @property
    def ativos_extras(self) -> list[Ativo]:
        """Ativos que atende além da obra principal (ativo_atual). Só valem os da própria equipe: se a pessoa ou o
        ativo mudou de coordenador, o vínculo deixa de contar."""
        if self.situacao == "DESMOBILIZADO":
            return []
        equipe = {self.coordenador_id, self.ativo_atual.coordenador_id if self.ativo_atual else None} - {None}
        return sorted((v.ativo for v in self.vinculos
                       if v.ativo_id != self.ativo_atual_id and v.ativo.coordenador_id in equipe), key=lambda a: a.nome)

    @property
    def ativos_vinculados(self) -> list[Ativo]:
        """Todos os ativos em que está: a obra principal primeiro, depois os adicionais."""
        if self.situacao == "DESMOBILIZADO":
            return []
        return ([self.ativo_atual] if self.ativo_atual else []) + self.ativos_extras

    @property
    def nomes_ativos_extras(self) -> str:
        return ", ".join(a.nome for a in self.ativos_extras)

    @property
    def pendencias_cadastro(self) -> list[str]:
        faltando = []
        if not self.cpf:
            faltando.append("CPF")
        if not self.matricula:
            faltando.append("matrícula")
        if not self.funcao:
            faltando.append("função")
        if not self.ativo_atual_id and self.situacao != "DESMOBILIZADO":
            faltando.append("ativo")
        return faltando


class ColaboradorAtivo(Base):
    """Ativo adicional de um colaborador que atende mais de uma obra. A principal continua em
    Colaborador.ativo_atual_id: é ela que as movimentações atualizam e que vale no fechamento."""

    __tablename__ = "colaborador_ativos"
    __table_args__ = (UniqueConstraint("colaborador_id", "ativo_id", name="uq_colaborador_ativo"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    colaborador_id: Mapped[int] = mapped_column(ForeignKey("colaboradores.id", ondelete="CASCADE"), index=True)
    ativo_id: Mapped[int] = mapped_column(ForeignKey("ativos.id", ondelete="CASCADE"), index=True)

    ativo: Mapped[Ativo] = relationship(lazy="joined")


# ---------------------------------------------------------------- fluxo diário

class Movimentacao(Auditoria, Base):
    __tablename__ = "movimentacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    colaborador_id: Mapped[int] = mapped_column(ForeignKey("colaboradores.id", ondelete="RESTRICT"), index=True)
    tipo: Mapped[str] = mapped_column(String(20))
    ativo_id: Mapped[int | None] = mapped_column(ForeignKey("ativos.id", ondelete="RESTRICT"))  # destino / onde estava
    # de onde a pessoa saiu: ativo do lançamento anterior dela (calculado pela linha do tempo)
    ativo_origem_id: Mapped[int | None] = mapped_column(ForeignKey("ativos.id", ondelete="SET NULL"))
    coordenador_id: Mapped[int | None] = mapped_column(ForeignKey("coordenadores.id", ondelete="SET NULL"))
    data_inicio: Mapped[date] = mapped_column(Date, index=True)
    data_fim: Mapped[date | None] = mapped_column(Date, index=True)
    observacoes: Mapped[str] = mapped_column(Text, default="")

    colaborador: Mapped[Colaborador] = relationship()
    ativo: Mapped[Ativo | None] = relationship(foreign_keys=[ativo_id])
    ativo_origem: Mapped[Ativo | None] = relationship(foreign_keys=[ativo_origem_id])
    coordenador: Mapped[Coordenador | None] = relationship()

    def dias_no_mes(self, ano: int, mes: int) -> int:
        """Dias do período (folga/férias/afastamento) que caem dentro do mês, inclusive."""
        if self.tipo not in TIPOS_COM_PERIODO:
            return 0
        inicio_mes = date(ano, mes, 1)
        fim_mes = date(ano, mes, monthrange(ano, mes)[1])
        ini = max(self.data_inicio, inicio_mes)
        fim = min(self.data_fim or self.data_inicio, fim_mes)
        return max((fim - ini).days + 1, 0)


class FechamentoMensal(Auditoria, Base):
    __tablename__ = "fechamento_mensal"
    __table_args__ = (UniqueConstraint("mes", "colaborador_id", name="uq_fechamento_mes_colaborador"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    mes: Mapped[date] = mapped_column(Date, index=True)  # sempre dia 1
    colaborador_id: Mapped[int] = mapped_column(ForeignKey("colaboradores.id", ondelete="RESTRICT"))
    ativo_id: Mapped[int | None] = mapped_column(ForeignKey("ativos.id", ondelete="RESTRICT"))
    coordenador_id: Mapped[int | None] = mapped_column(ForeignKey("coordenadores.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), default="MOBILIZADO_OBRA")
    inicio: Mapped[date | None] = mapped_column(Date)
    fim: Mapped[date | None] = mapped_column(Date)
    veiculo: Mapped[str] = mapped_column(String(2), default="")
    hospedagem: Mapped[str] = mapped_column(String(2), default="")
    dias_folga: Mapped[int] = mapped_column(Integer, default=0)
    dias_ferias: Mapped[int] = mapped_column(Integer, default=0)
    dias_afastado: Mapped[int] = mapped_column(Integer, default=0)
    observacao: Mapped[str] = mapped_column(Text, default="")

    colaborador: Mapped[Colaborador] = relationship()
    ativo: Mapped[Ativo | None] = relationship()
    coordenador: Mapped[Coordenador | None] = relationship()


class MesFechado(Base):
    """Quando um mês é fechado, só administradores podem alterá-lo."""

    __tablename__ = "meses_fechados"

    mes: Mapped[date] = mapped_column(Date, primary_key=True)
    fechado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    fechado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))


# ---------------------------------------------------------------- evidências PRO

class RegistroPRO(Auditoria, Base):
    __tablename__ = "registros_pro"

    id: Mapped[int] = mapped_column(primary_key=True)
    contratada_id: Mapped[int] = mapped_column(ForeignKey("contratadas.id", ondelete="RESTRICT"))
    ativo_id: Mapped[int] = mapped_column(ForeignKey("ativos.id", ondelete="RESTRICT"), index=True)
    coordenador_id: Mapped[int | None] = mapped_column(ForeignKey("coordenadores.id", ondelete="SET NULL"))
    data: Mapped[date] = mapped_column(Date, index=True)
    atividade: Mapped[str] = mapped_column(Text)
    apr: Mapped[str] = mapped_column(String(10), default="PENDENTE")
    pex: Mapped[str] = mapped_column(String(10), default="PENDENTE")
    cr: Mapped[str] = mapped_column(String(10), default="PENDENTE")
    lista_forum: Mapped[str] = mapped_column(String(10), default="PENDENTE")
    lista_rpac: Mapped[str] = mapped_column(String(10), default="PENDENTE")
    forum_aprovacao: Mapped[str] = mapped_column(String(10), default="PENDENTE")
    observacao: Mapped[str] = mapped_column(Text, default="")
    responsavel_acao: Mapped[str] = mapped_column(String(120), default="")
    proxima_acao: Mapped[str] = mapped_column(String(255), default="")
    link_evidencia: Mapped[str] = mapped_column(String(500), default="")
    prazo: Mapped[date | None] = mapped_column(Date)
    # PRO novo enviado pelo técnico: só entra na base geral (listas, painéis, planilha) depois de APROVADO
    aprovacao: Mapped[str] = mapped_column(String(12), default="APROVADO")
    decidido_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    decidido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    comentario_decisao: Mapped[str] = mapped_column(Text, default="")

    contratada: Mapped[Contratada] = relationship()
    ativo: Mapped[Ativo] = relationship()
    coordenador: Mapped[Coordenador | None] = relationship()

    def _situacoes(self) -> list[str]:
        return [getattr(self, campo) for campo in DOCUMENTOS_PRO]

    @property
    def qtd_ok(self) -> int:
        return sum(1 for s in self._situacoes() if s == "OK")

    @property
    def qtd_aplicaveis(self) -> int:
        return sum(1 for s in self._situacoes() if s != "NA")

    @property
    def documentos_em_aberto(self) -> list[str]:
        return [rotulo for campo, rotulo in DOCUMENTOS_PRO.items() if getattr(self, campo) in ("PENDENTE", "A_VALIDAR")]

    @property
    def status_documental(self) -> str:
        if self.qtd_aplicaveis == 0:
            return "Não aplicável"
        if self.qtd_ok == 0:
            return "Sem evidência"
        return "Completo" if self.qtd_ok == self.qtd_aplicaveis else "Incompleto"

    @property
    def aderencia(self) -> float | None:
        return round(self.qtd_ok / self.qtd_aplicaveis, 4) if self.qtd_aplicaveis else None

    @property
    def prazo_vencido(self) -> bool:
        return bool(self.prazo and self.prazo < date.today() and self.documentos_em_aberto)


# ---------------------------------------------------------------- histórico de alterações

class Alteracao(Base):
    """Rastreabilidade: cada campo de ativo ou colaborador alterado pelo sistema (quem, quando, de/para).
    Nome do usuário, do registro e do campo ficam gravados como estavam, para o histórico não mudar depois."""

    __tablename__ = "alteracoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"), index=True)
    usuario_nome: Mapped[str] = mapped_column(String(150), default="")
    perfil: Mapped[str] = mapped_column(String(20), default="")
    entidade: Mapped[str] = mapped_column(String(20), index=True)  # "ativo" ou "colaborador"
    entidade_id: Mapped[int] = mapped_column(Integer, index=True)
    entidade_nome: Mapped[str] = mapped_column(String(200), default="")
    campo: Mapped[str] = mapped_column(String(40))
    campo_rotulo: Mapped[str] = mapped_column(String(80), default="")
    valor_antigo: Mapped[str] = mapped_column(Text, default="")
    valor_novo: Mapped[str] = mapped_column(Text, default="")


# ---------------------------------------------------------------- pendências

class Pendencia(Auditoria, Base):
    """Algo que o coordenador responsável precisa resolver.

    AUTOMATICA: criada pelas regras (pendencias.py), identificada por `chave`; fecha sozinha
    quando a situação é corrigida. MANUAL: lançada pela equipe e concluída à mão."""

    __tablename__ = "pendencias"

    id: Mapped[int] = mapped_column(primary_key=True)
    chave: Mapped[str | None] = mapped_column(String(120), unique=True)  # só nas automáticas
    origem: Mapped[str] = mapped_column(String(12), default="MANUAL")
    categoria: Mapped[str] = mapped_column(String(30), default="MANUAL", index=True)
    titulo: Mapped[str] = mapped_column(String(200))
    descricao: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="ABERTA", index=True)
    coordenador_id: Mapped[int | None] = mapped_column(ForeignKey("coordenadores.id", ondelete="SET NULL"), index=True)
    ativo_id: Mapped[int | None] = mapped_column(ForeignKey("ativos.id", ondelete="SET NULL"))
    colaborador_id: Mapped[int | None] = mapped_column(ForeignKey("colaboradores.id", ondelete="SET NULL"))
    registro_pro_id: Mapped[int | None] = mapped_column(ForeignKey("registros_pro.id", ondelete="SET NULL"))
    prazo: Mapped[date | None] = mapped_column(Date)
    aberta_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    resolvida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolvida_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    comentario: Mapped[str] = mapped_column(Text, default="")
    notificada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # último e-mail que a incluiu

    coordenador: Mapped[Coordenador | None] = relationship()
    ativo: Mapped[Ativo | None] = relationship()
    colaborador: Mapped[Colaborador | None] = relationship()
    resolvida_por: Mapped[Usuario | None] = relationship(foreign_keys=[resolvida_por_id])


class Importacao(Base):
    """Histórico das planilhas importadas pela tela (quem, quando, qual arquivo e o relatório)."""

    __tablename__ = "importacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[str] = mapped_column(String(30), index=True)  # ativos | pro | ocorrencias
    arquivo: Mapped[str] = mapped_column(String(300), default="")
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    importado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
    relatorio: Mapped[str] = mapped_column(Text, default="")

    usuario: Mapped["Usuario | None"] = relationship()


class EnvioEmail(Base):
    """Histórico dos e-mails de pendências (enviados ou com falha)."""

    __tablename__ = "envios_email"

    id: Mapped[int] = mapped_column(primary_key=True)
    enviado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
    coordenador_id: Mapped[int | None] = mapped_column(ForeignKey("coordenadores.id", ondelete="SET NULL"))
    destinatarios: Mapped[str] = mapped_column(String(500), default="")
    assunto: Mapped[str] = mapped_column(String(200), default="")
    qtd_pendencias: Mapped[int] = mapped_column(Integer, default=0)
    sucesso: Mapped[bool] = mapped_column(Boolean, default=True)
    erro: Mapped[str] = mapped_column(Text, default="")

    coordenador: Mapped[Coordenador | None] = relationship()


# ---------------------------------------------------------------- transferências entre equipes

class SolicitacaoTransferencia(Auditoria, Base):
    """Coordenador pede para levar alguém da sua equipe a uma obra de outro coordenador.

    Só vira movimentação (e a pessoa só muda de equipe) quando o coordenador de destino aprova."""

    __tablename__ = "solicitacoes_transferencia"

    id: Mapped[int] = mapped_column(primary_key=True)
    colaborador_id: Mapped[int] = mapped_column(ForeignKey("colaboradores.id", ondelete="CASCADE"), index=True)
    tipo: Mapped[str] = mapped_column(String(20), default="TRANSFERIDO")
    ativo_id: Mapped[int] = mapped_column(ForeignKey("ativos.id", ondelete="RESTRICT"))
    coordenador_origem_id: Mapped[int | None] = mapped_column(ForeignKey("coordenadores.id", ondelete="SET NULL"))
    coordenador_destino_id: Mapped[int | None] = mapped_column(ForeignKey("coordenadores.id", ondelete="SET NULL"),
                                                               index=True)
    data_inicio: Mapped[date] = mapped_column(Date)
    observacoes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="PENDENTE", index=True)
    resposta: Mapped[str] = mapped_column(Text, default="")
    respondido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    respondido_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    movimentacao_id: Mapped[int | None] = mapped_column(ForeignKey("movimentacoes.id", ondelete="SET NULL"))

    colaborador: Mapped[Colaborador] = relationship()
    ativo: Mapped[Ativo] = relationship()
    coordenador_origem: Mapped[Coordenador | None] = relationship(foreign_keys=[coordenador_origem_id])
    coordenador_destino: Mapped[Coordenador | None] = relationship(foreign_keys=[coordenador_destino_id])
    solicitado_por: Mapped[Usuario | None] = relationship(foreign_keys="SolicitacaoTransferencia.criado_por_id")
    respondido_por: Mapped[Usuario | None] = relationship(foreign_keys=[respondido_por_id])


# ---------------------------------------------------------------- ocorrências (incidentes)

class Ocorrencia(Base):
    """Ocorrência de SST (quase acidente, acidente, desvio crítico...) vinda do export
    "13.Ocorrências - Base de Dados". A tabela é alimentada só pela planilha: cada
    importação substitui a base inteira (o export é sempre completo)."""

    __tablename__ = "ocorrencias"

    id: Mapped[int] = mapped_column(primary_key=True)
    data: Mapped[date] = mapped_column(Date, index=True)
    classificacao: Mapped[str] = mapped_column(String(60), default="", index=True)
    tipo_empregado: Mapped[str] = mapped_column(String(20), default="")  # Próprio / Terceiro
    empresa: Mapped[str] = mapped_column(String(80), default="")
    profissional_axia: Mapped[str] = mapped_column(String(150), default="")
    contrato: Mapped[str] = mapped_column(String(60), default="")
    fornecedor: Mapped[str] = mapped_column(String(150), default="")  # padronizado
    diretoria: Mapped[str] = mapped_column(String(80), default="")
    gerencia: Mapped[str] = mapped_column(String(120), default="")
    gerencia_executiva: Mapped[str] = mapped_column(String(120), default="")
    divisao: Mapped[str] = mapped_column(String(60), default="")
    uf: Mapped[str] = mapped_column(String(2), default="")
    instalacao_original: Mapped[str] = mapped_column(String(150), default="")
    instalacao: Mapped[str] = mapped_column(String(150), default="")  # padronizada
    ativo_id: Mapped[int | None] = mapped_column(ForeignKey("ativos.id", ondelete="SET NULL"))
    # responsável quando a instalação não é um ativo do sistema (ex.: LOTE 03); com ativo, vale o coordenador dele
    coordenador_id: Mapped[int | None] = mapped_column(ForeignKey("coordenadores.id", ondelete="SET NULL"))
    segmento: Mapped[str] = mapped_column(String(60), default="")
    gravidade: Mapped[str] = mapped_column(String(20), default="")
    potencial: Mapped[int | None] = mapped_column(Integer)
    grau_risco: Mapped[str] = mapped_column(String(20), default="")
    descricao: Mapped[str] = mapped_column(Text, default="")
    compromisso_vida: Mapped[str] = mapped_column(String(80), default="")
    dias_perdidos: Mapped[int | None] = mapped_column(Integer)
    dias_debitados: Mapped[int | None] = mapped_column(Integer)
    reabilitado: Mapped[str] = mapped_column(String(10), default="")
    agente_causador: Mapped[str] = mapped_column(String(120), default="")
    envolvido: Mapped[str] = mapped_column(String(80), default="")  # coluna "ID" do export (iniciais/nome)
    linha_planilha: Mapped[int] = mapped_column(Integer, default=0)
    arquivo: Mapped[str] = mapped_column(String(200), default="")
    importado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)

    ativo: Mapped[Ativo | None] = relationship()
    responsavel: Mapped[Coordenador | None] = relationship()


# ---------------------------------------------------------------- plano de ação

STATUS_PLANO = {"EXECUCAO": "Execução", "VERIFICACAO": "Verificação", "CONCLUIDO": "Concluído"}
ORDEM_STATUS_PLANO = {"EXECUCAO": 0, "VERIFICACAO": 1, "CONCLUIDO": 2}
CRITICIDADES_PLANO = {"ALTO": "Alto", "MODERADO": "Moderado", "BAIXO": "Baixo"}


class PlanoAcao(Base):
    """Plano de ação do export diário (ID P.A). A planilha atualiza os dados; o status pode ser
    atualizado no sistema pelo coordenador e, nesse caso, a planilha só o muda quando traz um avanço novo."""

    __tablename__ = "planos_acao"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_pa: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    data_registro: Mapped[date | None] = mapped_column(Date)
    regional: Mapped[str] = mapped_column(String(80), default="")
    projeto: Mapped[str] = mapped_column(String(150), default="")
    origem: Mapped[str] = mapped_column(String(80), default="")
    verificador: Mapped[str] = mapped_column(String(150), default="")
    executor: Mapped[str] = mapped_column(String(150), default="")
    responsaveis_copia: Mapped[str] = mapped_column(Text, default="")
    area_avaliada: Mapped[str] = mapped_column(String(150), default="")
    contratada: Mapped[str] = mapped_column(String(150), default="")
    requisito: Mapped[str] = mapped_column(Text, default="")
    descricao: Mapped[str] = mapped_column(Text, default="")
    plano: Mapped[str] = mapped_column(Text, default="")
    tema: Mapped[str] = mapped_column(String(150), default="")
    nome_uo: Mapped[str] = mapped_column(String(120), default="")
    ver_e_agir: Mapped[str] = mapped_column(String(10), default="")
    criticidade: Mapped[str] = mapped_column(String(12), default="", index=True)
    data_prazo: Mapped[date | None] = mapped_column(Date)
    data_finalizado: Mapped[date | None] = mapped_column(Date)
    status_prazo_planilha: Mapped[str] = mapped_column(String(40), default="")
    status_planilha: Mapped[str] = mapped_column(String(12), default="EXECUCAO")  # o que a última planilha diz
    status: Mapped[str] = mapped_column(String(12), default="EXECUCAO", index=True)  # status em vigor
    andamento: Mapped[str] = mapped_column(Text, default="")  # comentário do coordenador
    status_editado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    status_editado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ativo_id: Mapped[int | None] = mapped_column(ForeignKey("ativos.id", ondelete="SET NULL"), index=True)
    na_ultima_planilha: Mapped[bool] = mapped_column(Boolean, default=True)
    importado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizado_planilha_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    # conclusão informada pelo técnico e aprovada pelo coordenador (a planilha não mexe neste campo)
    data_conclusao: Mapped[date | None] = mapped_column(Date)

    ativo: Mapped[Ativo | None] = relationship()
    editado_por: Mapped["Usuario | None"] = relationship()


SITUACOES_SOLICITACAO_PLANO = {"PENDENTE": "Aguardando aprovação", "APROVADA": "Aprovada", "RECUSADA": "Recusada",
                               "CANCELADA": "Cancelada"}


class SolicitacaoPlano(Base):
    """Atualização de status de um plano de ação feita pelo técnico da obra. Só vale (e só chega aos dashboards
    gerais) depois que o coordenador do ativo aprova. Para concluir, o técnico informa a data e anexa o print do Obrasoft."""

    __tablename__ = "solicitacoes_plano"

    id: Mapped[int] = mapped_column(primary_key=True)
    plano_id: Mapped[int] = mapped_column(ForeignKey("planos_acao.id", ondelete="CASCADE"), index=True)
    ativo_id: Mapped[int | None] = mapped_column(ForeignKey("ativos.id", ondelete="SET NULL"), index=True)
    coordenador_id: Mapped[int | None] = mapped_column(ForeignKey("coordenadores.id", ondelete="SET NULL"), index=True)
    solicitante_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    solicitante_nome: Mapped[str] = mapped_column(String(150), default="")
    status_proposto: Mapped[str] = mapped_column(String(12))
    data_conclusao: Mapped[date | None] = mapped_column(Date)
    andamento: Mapped[str] = mapped_column(Text, default="")
    print_nome: Mapped[str] = mapped_column(String(255), default="")
    print_salvo: Mapped[str] = mapped_column(String(80), default="")
    print_tipo: Mapped[str] = mapped_column(String(120), default="")
    print_tamanho: Mapped[int] = mapped_column(Integer, default=0)
    situacao: Mapped[str] = mapped_column(String(12), default="PENDENTE", index=True)
    criada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    decidida_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    decidida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    comentario: Mapped[str] = mapped_column(Text, default="")

    plano: Mapped[PlanoAcao] = relationship()
    ativo: Mapped[Ativo | None] = relationship()
    decidida_por: Mapped["Usuario | None"] = relationship(foreign_keys=[decidida_por_id])


class VinculoProjeto(Base):
    """Nome do 'Projeto' no export do plano de ação -> ativo do sistema (definido na tela quando não casa sozinho)."""

    __tablename__ = "vinculos_projeto"

    id: Mapped[int] = mapped_column(primary_key=True)
    chave: Mapped[str] = mapped_column(String(200), unique=True)
    projeto: Mapped[str] = mapped_column(String(200), default="")
    ativo_id: Mapped[int | None] = mapped_column(ForeignKey("ativos.id", ondelete="CASCADE"))


STATUS_ACAO_INCIDENTE = {
    "CONCLUIDO_PRAZO": "Concluído no prazo",
    "CONCLUIDO_FORA": "Concluído fora do prazo",
    "EM_ANDAMENTO": "Em andamento",
    "EM_ATRASO": "Em atraso",
}


class AcaoIncidente(Base):
    """Ação de tratamento de incidente (export "Detalhamento de Ações"), identificada pelo ID Ação.
    A planilha traz o histórico completo; a situação (em andamento / em atraso) é recalculada pela data de hoje."""

    __tablename__ = "acoes_incidente"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_acao: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    id_plano: Mapped[int | None] = mapped_column(Integer, index=True)
    titulo: Mapped[str] = mapped_column(Text, default="")
    descricao: Mapped[str] = mapped_column(Text, default="")
    plano: Mapped[str] = mapped_column(Text, default="")  # título do plano = identificação do incidente
    incidente: Mapped[str] = mapped_column(Text, default="")
    tipo_incidente: Mapped[str] = mapped_column(String(80), default="")
    potencial_alto: Mapped[bool] = mapped_column(Boolean, default=False)
    data_incidente: Mapped[date | None] = mapped_column(Date)
    causa_raiz: Mapped[str] = mapped_column(Text, default="")
    responsavel: Mapped[str] = mapped_column(String(200), default="", index=True)
    matricula: Mapped[str] = mapped_column(String(40), default="")
    data_prevista: Mapped[date | None] = mapped_column(Date)
    data_conclusao: Mapped[date | None] = mapped_column(Date)
    comentario: Mapped[str] = mapped_column(Text, default="")
    status_planilha: Mapped[str] = mapped_column(String(80), default="")
    vp: Mapped[str] = mapped_column(String(120), default="")
    uo: Mapped[str] = mapped_column(String(120), default="")
    empresa: Mapped[str] = mapped_column(String(120), default="")
    local: Mapped[str] = mapped_column(String(120), default="")
    na_ultima_planilha: Mapped[bool] = mapped_column(Boolean, default=True)
    importado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    atualizado_planilha_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


STATUS_DOCUMENTO_PRO = {"AGUARDANDO": "Aguardando avaliação", "APROVADO": "Aprovado", "REPROVADO": "Reprovado"}


class DocumentoPRO(Base):
    """Arquivo de evidência do PRO (APR, PEX, CR, listas, fórum) enviado pelo sistema.
    Fica aguardando o coordenador do ativo avaliar: aprovado, o documento conta como OK no registro do PRO."""

    __tablename__ = "documentos_pro"

    id: Mapped[int] = mapped_column(primary_key=True)
    registro_pro_id: Mapped[int] = mapped_column(ForeignKey("registros_pro.id", ondelete="CASCADE"), index=True)
    campo: Mapped[str] = mapped_column(String(20))  # chave de DOCUMENTOS_PRO
    ativo_id: Mapped[int] = mapped_column(ForeignKey("ativos.id", ondelete="CASCADE"), index=True)
    coordenador_id: Mapped[int | None] = mapped_column(ForeignKey("coordenadores.id", ondelete="SET NULL"), index=True)
    data_documento: Mapped[date] = mapped_column(Date, index=True)
    arquivo_nome: Mapped[str] = mapped_column(String(255))
    arquivo_salvo: Mapped[str] = mapped_column(String(80), unique=True)
    tamanho: Mapped[int] = mapped_column(Integer, default=0)
    tipo_conteudo: Mapped[str] = mapped_column(String(120), default="")
    observacao: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="AGUARDANDO", index=True)
    enviado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    enviado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    avaliado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    avaliado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    comentario_avaliacao: Mapped[str] = mapped_column(Text, default="")
    # pedido do técnico para marcar o documento como "não se aplica" (sem arquivo); aprovado, vira N/A no registro
    nao_aplicavel: Mapped[bool] = mapped_column(Boolean, default=False)

    registro: Mapped[RegistroPRO] = relationship()
    ativo: Mapped[Ativo] = relationship()
    coordenador: Mapped[Coordenador | None] = relationship()
    enviado_por: Mapped[Usuario | None] = relationship(foreign_keys=[enviado_por_id])
    avaliado_por: Mapped[Usuario | None] = relationship(foreign_keys=[avaliado_por_id])


class NovidadeVista(Base):
    """Até quando o técnico já viu cada aba da Minha obra, por ativo (ver novidades.py)."""

    __tablename__ = "novidades_vistas"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    ativo_id: Mapped[int] = mapped_column(ForeignKey("ativos.id", ondelete="CASCADE"), index=True)
    aba: Mapped[str] = mapped_column(String(20))
    visto_ate: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Programacao(Auditoria, Base):
    """Programação antecipada de um técnico (onde estará, folga, férias...), alimentada pelo coordenador.
    Períodos de um mesmo técnico não se sobrepõem: programar um período substitui o que havia nesses dias."""

    __tablename__ = "programacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    colaborador_id: Mapped[int] = mapped_column(ForeignKey("colaboradores.id", ondelete="CASCADE"), index=True)
    coordenador_id: Mapped[int | None] = mapped_column(ForeignKey("coordenadores.id", ondelete="SET NULL"), index=True)
    tipo: Mapped[str] = mapped_column(String(20))
    ativo_id: Mapped[int | None] = mapped_column(ForeignKey("ativos.id", ondelete="SET NULL"))  # só em OBRA
    data_inicio: Mapped[date] = mapped_column(Date, index=True)
    data_fim: Mapped[date] = mapped_column(Date, index=True)
    observacoes: Mapped[str] = mapped_column(Text, default="")
    # folga/férias: o coordenador confirma no dia se o técnico saiu (CONFIRMADA) ou não (NAO_SAIU)
    confirmacao: Mapped[str] = mapped_column(String(12), default="")
    confirmacao_comentario: Mapped[str] = mapped_column(Text, default="")
    confirmado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    # confirmada (saiu): lançada automaticamente em Movimentações, que alimentam o fechamento mensal
    movimentacao_id: Mapped[int | None] = mapped_column(ForeignKey("movimentacoes.id", ondelete="SET NULL"))

    colaborador: Mapped[Colaborador] = relationship()
    coordenador: Mapped[Coordenador | None] = relationship()
    ativo: Mapped[Ativo | None] = relationship()

    def a_cobrar(self, hoje: date) -> str:
        """O que falta o coordenador responder: CONFIRMAR (começou e ninguém confirmou se saiu),
        ATUALIZAR (respondeu que não saiu e a programação ainda não foi refeita) ou "" (nada).
        Folga/férias lançada depois de já ter começado é registro do que aconteceu: não pergunta."""
        if self.tipo not in TIPOS_PROGRAMACAO_FOLGA or self.data_inicio > hoje:
            return ""
        if self.confirmacao == "NAO_SAIU":
            return "ATUALIZAR"
        if self.confirmacao:
            return ""
        lancada = self.criado_em.date() if self.criado_em else None
        return "CONFIRMAR" if lancada is None or lancada <= self.data_inicio else ""


class AgendaCoordenador(Auditoria, Base):
    """Cronograma de visitas: em que dias o coordenador visita cada um dos seus ativos e, nos outros dias, onde
    estará (escritório, deslocamento, folga, férias...). Pode visitar mais de um ativo no mesmo dia; os demais
    tipos ocupam o dia inteiro (programar um deles substitui o que havia nesses dias)."""

    __tablename__ = "agenda_coordenadores"

    id: Mapped[int] = mapped_column(primary_key=True)
    coordenador_id: Mapped[int] = mapped_column(ForeignKey("coordenadores.id", ondelete="CASCADE"), index=True)
    tipo: Mapped[str] = mapped_column(String(20))
    ativo_id: Mapped[int | None] = mapped_column(ForeignKey("ativos.id", ondelete="CASCADE"))  # só em VISITA
    data_inicio: Mapped[date] = mapped_column(Date, index=True)
    data_fim: Mapped[date] = mapped_column(Date, index=True)
    observacoes: Mapped[str] = mapped_column(Text, default="")

    coordenador: Mapped[Coordenador] = relationship()
    ativo: Mapped[Ativo | None] = relationship()
