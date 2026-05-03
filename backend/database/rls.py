"""Row-Level Security policies for multi-tenant workspace isolation."""

from sqlalchemy import text
from sqlalchemy.orm import Session

from database.manager import DatabaseManager


class RowLevelSecurity:
    """PostgreSQL Row-Level Security manager for tenant isolation."""

    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager

    def enable_rls(self) -> None:
        """Enable Row-Level Security on workspace-scoped tables."""
        with self.db_manager.engine.connect() as conn:
            conn.execute(text("""
                ALTER TABLE trade_ledger ENABLE ROW LEVEL SECURITY;
            """))
            conn.execute(text("""
                ALTER TABLE workspaces ENABLE ROW LEVEL SECURITY;
            """))
            conn.commit()

    def create_workspace_policy(self, table: str) -> None:
        """Create workspace_id-based RLS policy for a table."""
        with self.db_manager.engine.connect() as conn:
            conn.execute(text(f"""
                CREATE POLICY workspace_isolation_{table}
                ON {table}
                FOR ALL
                USING (workspace_id = current_setting('app.workspace_id', true)::uuid);
            """))
            conn.commit()

    def create_all_policies(self) -> None:
        """Create RLS policies for all workspace-scoped tables."""
        self.create_workspace_policy("trade_ledger")

    def set_workspace_context(self, session: Session, workspace_id: str) -> None:
        """Set workspace context for RLS policy evaluation."""
        session.execute(
            text("SET app.workspace_id = :workspace_id"),
            {"workspace_id": workspace_id}
        )
        session.commit()

    def create_workspaceIsolation_trigger(self) -> None:
        """Create trigger to auto-set workspace_id on insert."""
        with self.db_manager.engine.connect() as conn:
            conn.execute(text("""
                CREATE OR REPLACE FUNCTION set_workspace_id()
                RETURNS TRIGGER AS $$
                BEGIN
                    NEW.workspace_id := coalesce(
                        current_setting('app.workspace_id', true)::uuid,
                        NEW.workspace_id
                    );
                    RETURN NEW;
                END;
                $$ LANGUAGE plpgsql;
            """))
            conn.execute(text("""
                CREATE TRIGGER set_workspace_id_trigger
                BEFORE INSERT ON trade_ledger
                FOR EACH ROW
                EXECUTE FUNCTION set_workspace_id();
            """))
            conn.commit()