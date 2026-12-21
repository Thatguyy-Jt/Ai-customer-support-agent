"""Create return requests, pending actions, and audit events.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def foreign_key(table: str, column: str, parent: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column],
        [f"{parent}.id"],
        name=op.f(f"fk_{table}_{column}_{parent}"),
        ondelete="RESTRICT",
    )


def timestamp(name: str, *, nullable: bool = False, now: bool = False) -> sa.Column[sa.DateTime]:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.func.now() if now else None,
        nullable=nullable,
    )


def upgrade() -> None:
    op.execute(sa.schema.CreateSequence(sa.Sequence("return_reference_seq", start=1001)))
    op.execute(sa.schema.CreateSequence(sa.Sequence("ticket_reference_seq", start=2001)))

    op.add_column("support_tickets", sa.Column("idempotency_key", sa.Uuid(), nullable=True))
    op.create_unique_constraint(
        op.f("uq_support_tickets_idempotency_key"), "support_tickets", ["idempotency_key"]
    )

    op.create_table(
        "return_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("reference", sa.Text(), nullable=False),
        sa.Column("order_item_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("policy_document_id", sa.Uuid(), nullable=False),
        sa.Column("policy_version", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.Uuid(), nullable=False),
        timestamp("confirmed_at"),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        timestamp("created_at", now=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_return_requests")),
        foreign_key("return_requests", "order_item_id", "order_items"),
        foreign_key("return_requests", "policy_document_id", "documents"),
        foreign_key("return_requests", "reviewed_by", "users"),
        sa.UniqueConstraint("reference", name=op.f("uq_return_requests_reference")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_return_requests_idempotency_key")),
        sa.CheckConstraint(
            "status IN ('pending_review', 'approved', 'rejected')",
            name=op.f("ck_return_requests_status"),
        ),
    )
    op.create_index(
        "uq_return_requests_open_item",
        "return_requests",
        ["order_item_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending_review', 'approved')"),
    )

    op.create_table(
        "pending_actions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        timestamp("expires_at"),
        timestamp("created_at", now=True),
        timestamp("resolved_at", nullable=True),
        sa.Column("result_reference", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pending_actions")),
        foreign_key("pending_actions", "conversation_id", "conversations"),
        foreign_key("pending_actions", "user_id", "users"),
        sa.CheckConstraint(
            "kind IN ('return_request', 'support_ticket')", name=op.f("ck_pending_actions_kind")
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'confirmed', 'cancelled', 'replaced')",
            name=op.f("ck_pending_actions_status"),
        ),
    )
    op.create_index(
        "uq_pending_actions_pending_conversation",
        "pending_actions",
        ["conversation_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )

    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("resource_type", sa.Text(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("trace_id", sa.Text(), nullable=False),
        timestamp("occurred_at", now=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_events")),
        foreign_key("audit_events", "actor_id", "users"),
    )
    op.create_index("ix_audit_events_resource", "audit_events", ["resource_type", "resource_id"])


def downgrade() -> None:
    op.drop_table("audit_events")
    op.drop_table("pending_actions")
    op.drop_table("return_requests")
    op.drop_constraint(
        op.f("uq_support_tickets_idempotency_key"), "support_tickets", type_="unique"
    )
    op.drop_column("support_tickets", "idempotency_key")
    op.execute("DROP SEQUENCE ticket_reference_seq")
    op.execute("DROP SEQUENCE return_reference_seq")
