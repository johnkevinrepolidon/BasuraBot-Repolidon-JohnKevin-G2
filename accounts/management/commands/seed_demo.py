from datetime import time

from django.core.management.base import BaseCommand

from accounts.models import Barangay, User
from schedules.models import Announcement, RouteSchedule

BARANGAYS = ["Mambaling", "Basak San Nicolas", "Labangon", "Punta Princesa", "Pasil", "Guadalupe"]

SCHEDULES = {
    "Mambaling": [
        ("BIODEGRADABLE", "Mambaling Main Road", "MON", time(6, 0)),
        ("RECYCLABLE", "Mambaling Main Road", "WED", time(7, 30)),
        ("RESIDUAL", "Mambaling Interior Streets", "FRI", time(6, 30)),
        ("BIODEGRADABLE", "Mambaling Market Area", "THU", time(5, 30)),
    ],
    "Labangon": [
        ("BIODEGRADABLE", "Labangon Highway", "TUE", time(6, 0)),
        ("RECYCLABLE", "Labangon Highway", "SAT", time(7, 0)),
    ],
}

ANNOUNCEMENTS = {
    "Mambaling": [
        ("Segregate before you set out your waste",
         "Please set out your garbage only on your scheduled collection day."),
        ("Recyclables collection moved to the barangay hall",
         "This month, bring clean plastic bottles and paper to the barangay hall every Wednesday morning."),
    ],
    "Labangon": [
        ("Drainage cleanup this weekend",
         "Residents are invited to join the drainage cleanup on Saturday at 7 AM."),
    ],
}


class Command(BaseCommand):
    help = "Create demo barangays, test accounts and sample schedules/announcements (safe to run many times)."

    def handle(self, *args, **options):
        for name in BARANGAYS:
            Barangay.objects.get_or_create(barangay_name=name, city_municipality="Cebu City")
        mambaling = Barangay.objects.get(barangay_name="Mambaling")
        labangon = Barangay.objects.get(barangay_name="Labangon")

        accounts = [
            ("staff@basurabot.test", "Staff12345", "Maria Santos (Staff)", "09171110001", User.Role.STAFF, mambaling),
            ("staff2@basurabot.test", "Staff12345", "Jose Reyes (Staff)", "09171110002", User.Role.STAFF, labangon),
            ("resident@basurabot.test", "Resident123", "Juan Dela Cruz", "09172220001", User.Role.RESIDENT, mambaling),
            ("resident2@basurabot.test", "Resident123", "Ana Cruz", "09172220002", User.Role.RESIDENT, labangon),
        ]
        for email, password, name, mobile, role, barangay in accounts:
            if not User.objects.filter(email=email).exists():
                User.objects.create_user(
                    email=email, password=password, full_name=name,
                    mobile_number=mobile, role=role, barangay=barangay,
                )

        staff_by_barangay = {
            "Mambaling": User.objects.get(email="staff@basurabot.test"),
            "Labangon": User.objects.get(email="staff2@basurabot.test"),
        }
        barangay_by_name = {"Mambaling": mambaling, "Labangon": labangon}

        for barangay_name, rows in SCHEDULES.items():
            for category, route, day, at in rows:
                RouteSchedule.objects.get_or_create(
                    barangay=barangay_by_name[barangay_name], route_name=route,
                    collection_day=day, collection_time=at,
                    defaults={"waste_category": category},
                )
        for barangay_name, rows in ANNOUNCEMENTS.items():
            for title, message in rows:
                Announcement.objects.get_or_create(
                    barangay=barangay_by_name[barangay_name], title=title,
                    defaults={"posted_by": staff_by_barangay[barangay_name], "message": message},
                )

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write("Staff:    staff@basurabot.test / Staff12345")
        self.stdout.write("Resident: resident@basurabot.test / Resident123")