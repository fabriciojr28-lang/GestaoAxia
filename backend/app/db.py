from pathlib import Path

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import get_config


class Base(DeclarativeBase):
    pass


def _criar_engine(caminho: str):
    if caminho != ":memory:":
        Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{caminho}",
        connect_args={"check_same_thread": False, "timeout": 20},
    )

    @event.listens_for(engine, "connect")
    def _pragmas(conexao, _):
        cur = conexao.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")  # leituras e escritas simultâneas de vários usuários
        cur.close()

    return engine


engine = _criar_engine(get_config().database_path)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def criar_tabelas(engine=engine):
    """Cria as tabelas que faltam e acrescenta colunas novas às que já existem.

    O create_all só cria tabelas inteiras; sem isto, um banco antigo (ex.: o volume da VPS)
    quebraria quando um modelo ganha campos. Colunas novas entram vazias (NULL ou o padrão)."""
    Base.metadata.create_all(engine)
    existentes = inspect(engine)
    with engine.begin() as conn:
        for tabela in Base.metadata.sorted_tables:
            atuais = {c["name"] for c in existentes.get_columns(tabela.name)}
            for coluna in tabela.columns:
                if coluna.name in atuais:
                    continue
                tipo = coluna.type.compile(engine.dialect)
                padrao = ""
                if coluna.default is not None and coluna.default.is_scalar:
                    valor = coluna.default.arg
                    padrao = f" DEFAULT {int(valor) if isinstance(valor, bool) else repr(valor)}"
                conn.exec_driver_sql(f'ALTER TABLE "{tabela.name}" ADD COLUMN "{coluna.name}" {tipo}{padrao}')


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
