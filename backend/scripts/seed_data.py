import asyncio
from datetime import datetime
from app.database import async_session_maker
from app.models import Organization, User, Department, UserDepartment
from app.core.security import hash_password
from app.config import settings


async def seed_data():
    async with async_session_maker() as session:
        # 1. Create default organization
        org = Organization(
            id=settings.DEFAULT_ORG_ID,
            name="默认组织",
            status="active",
            created_at=datetime.utcnow()
        )
        session.add(org)

        # 2. Create default department
        dept = Department(
            org_id=settings.DEFAULT_ORG_ID,
            parent_id=None,
            name="总部",
            sort_order=0,
            created_at=datetime.utcnow()
        )
        session.add(dept)
        await session.flush()

        # 3. Create admin user
        admin = User(
            org_id=settings.DEFAULT_ORG_ID,
            email="admin@example.com",
            name="管理员",
            role="admin",
            status="active",
            password_hash=hash_password("admin123"),
            created_at=datetime.utcnow()
        )
        session.add(admin)
        await session.flush()

        # 4. Link admin to department
        user_dept = UserDepartment(
            user_id=admin.id,
            department_id=dept.id
        )
        session.add(user_dept)

        await session.commit()
        print("✓ Seed data created successfully")
        print(f"  - Organization: {org.name} (id={org.id})")
        print(f"  - Department: {dept.name} (id={dept.id})")
        print(f"  - Admin user: {admin.email} / admin123")


if __name__ == "__main__":
    asyncio.run(seed_data())
