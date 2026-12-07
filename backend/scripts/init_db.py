#!/usr/bin/env python3
"""初始化事件衍生库（Alembic upgrade head）并创建初始管理员。

用法：
    python scripts/init_db.py --admin-password '<强密码>'
或先在 system/.env 配置 INITIAL_ADMIN_PASSWORD 后直接运行。
"""

from __future__ import annotations

import argparse
import sys
import uuid
from datetime import datetime
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.models import User  # noqa: E402
from app.security import hash_password  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--admin-password", default="", help="初始管理员密码")
    parser.add_argument("--username", default="admin")
    args = parser.parse_args()

    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    command.upgrade(cfg, "head")

    settings = get_settings()
    engine = create_engine(f"sqlite:///{settings.knowledge_db_path.as_posix()}")
    with Session(engine) as session:
        exists = session.execute(
            select(User).where(User.username == args.username)
        ).scalar_one_or_none()
        if exists:
            print(f"[skip] user already exists: {args.username}")
        else:
            password = args.admin_password or settings.initial_admin_password
            if not password:
                raise SystemExit(
                    "未提供初始管理员密码：使用 --admin-password 或配置 INITIAL_ADMIN_PASSWORD"
                )
            session.add(
                User(
                    user_id=uuid.uuid4().hex,
                    username=args.username,
                    password_hash=hash_password(password),
                    role="admin",
                    disabled=0,
                    created_at=datetime.now().isoformat(timespec="seconds"),
                )
            )
            session.commit()
            print(f"[ok] admin created: {args.username}")
    print(f"[ok] database ready: {settings.knowledge_db_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
