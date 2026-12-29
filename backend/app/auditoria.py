"""Histórico de alterações de ativos e colaboradores feitas no sistema (tabela `alteracoes`).

Uso: `antes = foto(obj)` antes de mudar o registro e `registrar(db, usuario, obj, antes)` depois, antes do commit.
As importações de planilha não passam por aqui (o relatório de cada importação já lista o que mudou).
"""
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m

ROTULOS = {
    "colaborador": {
        "nome": "Nome", "cpf": "CPF", "matricula": "Matrícula", "funcao": "Função", "tipo_engenharia": "Engenharia",
        "coordenador_id": "Coordenador", "ativo_atual_id": "Ativo / obra",
        "nomes_ativos_extras": "Ativos adicionais", "situacao": "Situação",
        "data_admissao": "Admissão", "data_demissao": "Demissão", "uf_origem": "Estado de origem",
        "cidade_origem": "Cidade de origem", "telefone_corporativo": "Telefone corporativo",
        "telefone_pessoal": "Telefone pessoal", "email_corporativo": "E-mail corporativo",
        "email_pessoal": "E-mail pessoal", "veiculo": "Veículo", "hospedagem": "Hospedagem",
    },
    "ativo": {
        "nome": "Nome", "codigo": "Código", "numero": "Número", "tipo_engenharia": "Engenharia", "uf": "UF",
        "municipio": "Município", "coordenador_id": "Coordenador", "em_uso": "Em uso",
        "numero_contrato": "Nº do contrato", "tipo_ativo": "Tipo de ativo", "efetivo": "Efetivo da obra",
        "situacao_obra": "Situação da obra", "situacao_tst": "Situação TST", "construtora": "Construtora",
        "gestor_axia": "Gestor Axia", "telefone_gestor_axia": "Telefone do gestor Axia",
        "gestor_fiscalizacao": "Gestor da fiscalização", "telefone_fiscalizacao": "Telefone da fiscalização",
        "tecnico_sst": "Técnico SST (Matriz)", "inicio_obra": "Início da obra",
        "energizacao_prevista": "Energização prevista", "finalizacao_obra": "Finalização da obra",
        "observacoes": "Observações",
    },
}

_REFERENCIAS = {"coordenador_id": m.Coordenador, "ativo_atual_id": m.Ativo}


def _entidade(obj) -> str:
    return "ativo" if isinstance(obj, m.Ativo) else "colaborador"


def foto(obj) -> dict:
    return {campo: getattr(obj, campo) for campo in ROTULOS[_entidade(obj)]}


def _texto(db: Session, campo: str, valor) -> str:
    if valor is None or valor == "":
        return ""
    if campo in _REFERENCIAS:
        ref = db.get(_REFERENCIAS[campo], valor)
        return ref.nome if ref else str(valor)
    if isinstance(valor, bool):
        return "sim" if valor else "não"
    if isinstance(valor, date):
        return f"{valor:%d/%m/%Y}"
    return str(valor)


def registrar(db: Session, usuario: m.Usuario, obj, antes: dict) -> int:
    """Grava uma linha por campo que mudou. Devolve quantos campos mudaram."""
    with db.no_autoflush:  # não grava antes da hora: o salvar() trata nome repetido com mensagem amigável
        return _comparar(db, usuario, obj, _entidade(obj), antes)


def _comparar(db: Session, usuario: m.Usuario, obj, entidade: str, antes: dict) -> int:
    n = 0
    for campo, valor_antes in antes.items():
        valor_depois = getattr(obj, campo)
        vazio = (None, "")
        if valor_antes == valor_depois or (valor_antes in vazio and valor_depois in vazio):
            continue
        db.add(m.Alteracao(
            usuario_id=usuario.id, usuario_nome=usuario.nome, perfil=usuario.perfil, entidade=entidade,
            entidade_id=obj.id, entidade_nome=obj.nome, campo=campo, campo_rotulo=ROTULOS[entidade][campo],
            valor_antigo=_texto(db, campo, valor_antes), valor_novo=_texto(db, campo, valor_depois)))
        n += 1
    return n


def campos_do_tecnico(db: Session, entidade: str) -> set[tuple[int, str]]:
    """(id, campo) cuja última alteração no sistema foi do próprio técnico: as planilhas não sobrescrevem."""
    ultimas: dict[tuple[int, str], str] = {}
    for ent_id, campo, perfil in db.execute(
            select(m.Alteracao.entidade_id, m.Alteracao.campo, m.Alteracao.perfil)
            .where(m.Alteracao.entidade == entidade).order_by(m.Alteracao.em, m.Alteracao.id)):
        ultimas[(ent_id, campo)] = perfil
    return {chave for chave, perfil in ultimas.items() if perfil == "tecnico"}
