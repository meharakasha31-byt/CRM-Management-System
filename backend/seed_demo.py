import sys
from datetime import date, datetime, time, timezone
from sqlalchemy import select
from app.core.security import password_hash
from app.db.database import SessionLocal
from app.models.attendance import Holiday, LeaveBalance, LeaveType, WorkingShift
from app.models.identity import Role, User
from app.models.organization import Department, Designation, EmployeeProfile, Team, team_members
from app.models.projects import Client, Project, ProjectMembership, Task
from app.models.collaboration import Announcement, Meeting, MeetingParticipant
from app.models.interns import Intern, InternMentor

ACCOUNTS = [
    {"email":"admin@deepvision.demo","password":"Demo@Admin2024!","display_name":"Alex Admin","role_key":"admin","employee_code":"EMP-001"},
    {"email":"ceo@deepvision.demo","password":"Demo@CEO2024!","display_name":"Victoria CEO","role_key":"ceo","employee_code":"EMP-002"},
    {"email":"teamlead@deepvision.demo","password":"Demo@Lead2024!","display_name":"Sam TeamLead","role_key":"team_lead","employee_code":"EMP-003"},
    {"email":"employee@deepvision.demo","password":"Demo@Emp2024!","display_name":"Jordan Employee","role_key":"employee","employee_code":"EMP-004"},
]

def seed():
    with SessionLocal() as db:
        if not db.scalar(select(Role).where(Role.key == "admin").limit(1)):
            print("ERROR: Run alembic upgrade head first"); return 1
        print("DeepVision CRM - Demo Seed")
        # Departments
        departments = {}
        for name, code in [("Engineering","ENG"),("Product","PROD"),("Design","DES"),("Human Resources","HR")]:
            ex = db.scalar(select(Department).where(Department.name == name))
            if ex:
                departments[code] = ex
            else:
                d = Department(name=name, code=code)
                db.add(d); db.flush(); departments[code] = d
                print(f"  + Department: {name}")
        # Designations
        designations = {}
        for title in ["Software Engineer","Senior Engineer","Team Lead","Product Manager","HR Manager","Chief Executive Officer"]:
            ex = db.scalar(select(Designation).where(Designation.title == title))
            if ex:
                designations[title] = ex
            else:
                d = Designation(title=title)
                db.add(d); db.flush(); designations[title] = d
        # Teams
        teams = {}
        for tname, dcode in [("Backend Team","ENG"),("Frontend Team","ENG"),("Product Team","PROD")]:
            dept = departments.get(dcode)
            if dept:
                ex = db.scalar(select(Team).where(Team.name == tname))
                if ex:
                    teams[tname] = ex
                else:
                    t = Team(name=tname, department_id=dept.id)
                    db.add(t); db.flush(); teams[tname] = t
                    print(f"  + Team: {tname}")
        # Shift
        shift = db.scalar(select(WorkingShift).where(WorkingShift.name == "Standard"))
        if not shift:
            shift = WorkingShift(name="Standard", starts_at=time(9,0), ends_at=time(17,0), grace_minutes=15)
            db.add(shift); db.flush()
            print("  + Shift: Standard 09:00-17:00")
        # Holidays
        for hdate, hname in [(date(2024,1,1),"New Years Day"),(date(2024,12,25),"Christmas Day")]:
            if not db.scalar(select(Holiday).where(Holiday.holiday_date == hdate)):
                db.add(Holiday(holiday_date=hdate, name=hname))
        # Leave Types - real fields: key, name, annual_allowance, is_paid
        leave_types = {}
        for lt_name, lt_key, lt_days, lt_paid in [
                ("Annual Leave","annual",20,True),
                ("Sick Leave","sick",10,True),
                ("Casual Leave","casual",5,True),
                ("Unpaid Leave","unpaid",0,False)]:
            ex = db.scalar(select(LeaveType).where(LeaveType.name == lt_name))
            if ex:
                leave_types[lt_key] = ex
            else:
                lt = LeaveType(key=lt_key, name=lt_name, annual_allowance=lt_days, is_paid=lt_paid)
                db.add(lt); db.flush(); leave_types[lt_key] = lt
                print(f"  + Leave type: {lt_name}")
        # Users
        created_users = {}
        for account in ACCOUNTS:
            ex = db.scalar(select(User).where(User.email == account["email"]))
            if ex:
                created_users[account["role_key"]] = ex
                print(f"  - Already exists: {account['email']}")
                continue
            role = db.scalar(select(Role).where(Role.key == account["role_key"]))
            if not role:
                continue
            user = User(
                email=account["email"],
                display_name=account["display_name"],
                password_hash=password_hash.hash(account["password"]),
                roles=[role]
            )
            db.add(user); db.flush()
            created_users[account["role_key"]] = user
            print(f"  + Account: {account['email']}")
            rk = account["role_key"]
            dept_id = departments["HR"].id if rk == "admin" else (None if rk == "ceo" else departments.get("ENG", list(departments.values())[0]).id)
            team_id = None if rk in ("admin","ceo") else (teams.get("Backend Team").id if teams.get("Backend Team") else None)
            desig_map = {"admin":"HR Manager","ceo":"Chief Executive Officer","team_lead":"Team Lead","employee":"Software Engineer"}
            desig_id = designations.get(desig_map[rk], list(designations.values())[0]).id
            profile = EmployeeProfile(
                user_id=user.id, employee_code=account["employee_code"],
                department_id=dept_id, team_id=team_id, designation_id=desig_id,
                shift_id=shift.id, joined_on=date(2023,1,15), employment_status="active"
            )
            db.add(profile); db.flush()
            if team_id and rk in ("team_lead","employee"):
                db.execute(team_members.insert().values(team_id=team_id, user_id=user.id))
            # Leave balances - real fields: user_id, leave_type_id, year, allocated_days, used_days
            for lt_key2, lt_obj in leave_types.items():
                if float(lt_obj.annual_allowance) > 0:
                    db.add(LeaveBalance(user_id=user.id, leave_type_id=lt_obj.id, year=2024, allocated_days=lt_obj.annual_allowance, used_days=0))
        db.flush()
        # Client - real field: company_name
        client = db.scalar(select(Client).where(Client.company_name == "Demo Corp"))
        if not client:
            au = created_users.get("admin")
            client = Client(company_name="Demo Corp", status="active", created_by_id=au.id if au else None)
            db.add(client); db.flush()
            print("  + Client: Demo Corp")
        # Projects
        au = created_users.get("admin"); tl = created_users.get("team_lead"); em = created_users.get("employee")
        projects = []
        for pname, pdesc, pstatus, ppri in [
                ("CRM Platform MVP","Build the core CRM modules","active","high"),
                ("Mobile App v2","React Native app","planned","medium"),
                ("API Gateway","Microservices migration","active","urgent")]:
            ex = db.scalar(select(Project).where(Project.name == pname))
            if ex:
                projects.append(ex)
            else:
                p = Project(name=pname, description=pdesc, status=pstatus, priority=ppri,
                            start_date=date(2024,1,1), deadline=date(2024,12,31),
                            created_by_id=au.id if au else em.id, client_id=client.id)
                db.add(p); db.flush(); projects.append(p)
                print(f"  + Project: {pname}")
                for u, r in [(au,"admin"),(tl,"lead"),(em,"member")]:
                    if u:
                        db.add(ProjectMembership(project_id=p.id, user_id=u.id, membership_role=r, added_by_id=au.id if au else u.id))
        db.flush()
        # Tasks
        if projects and em:
            p0 = projects[0]
            for ttitle, tdesc, tstatus, tpri, tprog in [
                    ("Design database schema","PostgreSQL schema design","completed","high",100),
                    ("Implement auth API","JWT and TOTP flow","in_progress","urgent",60),
                    ("Build React dashboard","Frontend components","in_progress","high",40),
                    ("Write API tests","Unit tests","to_do","medium",0),
                    ("Deploy to staging","CI/CD setup","to_do","medium",0)]:
                if not db.scalar(select(Task).where(Task.title == ttitle)):
                    db.add(Task(project_id=p0.id, title=ttitle, description=tdesc, status=tstatus, priority=tpri,
                                assigned_to_id=em.id, created_by_id=tl.id if tl else em.id,
                                due_date=date(2024,6,30), progress=tprog))
            db.flush()
            print("  + 5 tasks created")
        # Intern
        if au and tl and em:
            int_email = "intern@deepvision.demo"
            int_user = db.scalar(select(User).where(User.email == int_email))
            if not int_user:
                emp_role = db.scalar(select(Role).where(Role.key == "employee"))
                int_user = User(email=int_email, display_name="Casey Intern", password_hash=password_hash.hash("Demo@Intern2024!"), roles=[emp_role] if emp_role else [])
                db.add(int_user); db.flush()
                bt = teams.get("Backend Team")
                intern = Intern(user_id=int_user.id, intern_code="INT-001", team_id=bt.id if bt else None, start_date=date(2024,1,15), end_date=date(2024,7,15), stipend=500, status="active", certificate_status="not_eligible")
                db.add(intern); db.flush()
                db.add(InternMentor(intern_id=intern.user_id, mentor_id=tl.id, assigned_by_id=au.id))
                print("  + Intern: Casey Intern")
        # Announcement
        if au and not db.scalar(select(Announcement).where(Announcement.title == "Welcome to DeepVision CRM")):
            db.add(Announcement(
                title="Welcome to DeepVision CRM",
                body="DeepVision CRM is now live. Explore your role dashboard.",
                scope_type="company",
                created_by_id=au.id,
                status="published",
                published_at=datetime.now(timezone.utc),
            ))
            print("  + Announcement published")
        # Meeting - MeetingParticipant uses invitation_status not status
        if au and not db.scalar(select(Meeting).where(Meeting.title == "Q4 Kickoff Meeting")):
            mtg = Meeting(title="Q4 Kickoff Meeting", agenda="Q3 review and Q4 planning", starts_at=datetime(2024,10,1,10,0,tzinfo=timezone.utc), ends_at=datetime(2024,10,1,11,30,tzinfo=timezone.utc), organizer_id=au.id, visibility="company", status="scheduled", location="Conference Room A")
            db.add(mtg); db.flush()
            for u in [au, tl, em]:
                if u:
                    db.add(MeetingParticipant(meeting_id=mtg.id, user_id=u.id, invitation_status="accepted"))
            print("  + Meeting: Q4 Kickoff")
        db.commit()
        print("")
        print("Seed complete!")
        print("admin@deepvision.demo     / Demo@Admin2024!")
        print("ceo@deepvision.demo       / Demo@CEO2024!")
        print("teamlead@deepvision.demo  / Demo@Lead2024!")
        print("employee@deepvision.demo  / Demo@Emp2024!")
        print("intern@deepvision.demo    / Demo@Intern2024!")
        print("Admin and CEO need TOTP MFA at first login (scan QR code).")
        return 0

if __name__ == "__main__":
    sys.exit(seed())