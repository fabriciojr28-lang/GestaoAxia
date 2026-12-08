"""Configuração lida 100% de variáveis de ambiente.

Na VPS as variáveis vêm da stack do Portainer (docker-compose.yml).
Localmente, você pode criar backend/.env (ignorado pelo git) — veja .env.example.
Nenhum valor é definido no código: se faltar alguma variável, a aplicação não sobe
e informa exatamente qual está faltando.
"""
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

OBRIGATORIAS = [
    "SECRET_KEY",
    "TOKEN_EXPIRA_MINUTOS",
    "DATABASE_PATH",
    "ADMIN_EMAIL",
    "ADMIN_SENHA",
    "ADMIN_NOME",
    "CORS_ORIGINS",
    "FRONTEND_DIST",
    "API_URL",
    # e-mail das pendências (SMTP_HOST vazio = envio desligado)
    "SMTP_HOST",
    "SMTP_PORTA",
    "SMTP_USUARIO",
    "SMTP_SENHA",
    "SMTP_REMETENTE",
    "SMTP_SEGURANCA",
    "EMAIL_LEMBRETE_DIAS",
    "PENDENCIAS_VERIFICAR_MINUTOS",
    "APP_URL",
]


def _carregar_env_local() -> None:
    """Para desenvolvimento local: lê backend/.env se existir (não sobrescreve o ambiente)."""
    arquivo = Path(__file__).resolve().parent.parent / ".env"
    if not arquivo.exists():
        return
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        os.environ.setdefault(chave.strip(), valor.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Config:
    secret_key: str
    token_expira_minutos: int
    database_path: str
    admin_email: str
    admin_senha: str
    admin_nome: str
    cors_origins: list[str]
    frontend_dist: str  # pasta do build do React; vazio = não servir frontend (dev)
    api_url: str  # endereço público da API usado pelas telas; vazio = mesmo endereço (/api)
    smtp_host: str  # vazio = não envia e-mails
    smtp_porta: int
    smtp_usuario: str
    smtp_senha: str
    smtp_remetente: str
    smtp_seguranca: str  # STARTTLS, SSL ou NENHUMA
    email_lembrete_dias: int  # reenvia o resumo das pendências em aberto a cada N dias; 0 = só avisa as novas
    pendencias_verificar_minutos: int  # intervalo da verificação automática; 0 = desligada
    app_url: str  # endereço das telas, para o link do e-mail; vazio = sem link


@lru_cache
def get_config() -> Config:
    _carregar_env_local()
    faltando = [nome for nome in OBRIGATORIAS if nome not in os.environ]
    if faltando:
        raise RuntimeError(
            "Variáveis de ambiente obrigatórias não definidas: " + ", ".join(faltando)
            + ". Configure-as na stack do Portainer (ou em backend/.env localmente)."
        )
    if len(os.environ["SECRET_KEY"]) < 32:
        raise RuntimeError("SECRET_KEY deve ter pelo menos 32 caracteres.")
    return Config(
        secret_key=os.environ["SECRET_KEY"],
        token_expira_minutos=int(os.environ["TOKEN_EXPIRA_MINUTOS"]),
        database_path=os.environ["DATABASE_PATH"],
        admin_email=os.environ["ADMIN_EMAIL"].strip().lower(),
        admin_senha=os.environ["ADMIN_SENHA"],
        admin_nome=os.environ["ADMIN_NOME"],
        cors_origins=[o.strip() for o in os.environ["CORS_ORIGINS"].split(",") if o.strip()],
        frontend_dist=os.environ["FRONTEND_DIST"].strip(),
        api_url=os.environ["API_URL"].strip().rstrip("/"),
        smtp_host=os.environ["SMTP_HOST"].strip(),
        smtp_porta=int(os.environ["SMTP_PORTA"].strip() or 0),
        smtp_usuario=os.environ["SMTP_USUARIO"].strip(),
        smtp_senha=os.environ["SMTP_SENHA"],
        smtp_remetente=os.environ["SMTP_REMETENTE"].strip(),
        smtp_seguranca=_seguranca(os.environ["SMTP_SEGURANCA"]),
        email_lembrete_dias=int(os.environ["EMAIL_LEMBRETE_DIAS"].strip() or 0),
        pendencias_verificar_minutos=int(os.environ["PENDENCIAS_VERIFICAR_MINUTOS"].strip() or 0),
        app_url=os.environ["APP_URL"].strip().rstrip("/"),
    )


def _seguranca(valor: str) -> str:
    valor = valor.strip().upper()
    if valor not in ("STARTTLS", "SSL", "NENHUMA"):
        raise RuntimeError("SMTP_SEGURANCA deve ser STARTTLS, SSL ou NENHUMA.")
    return valor
