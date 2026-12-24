from django.db import migrations
from django.utils import timezone

BATCH = 1000
FIELDS = ("organization", "region", "department", "directorate", "division", "rank")


def backfill(apps, schema_editor):
    """
    Lavozim tarixi faqat bazada ANIQ yozilgan ma'lumotdan tuziladi:
      - xodim yuborgan har bir arizadagi "surat" (o'sha kundagi tashkilot, departament, ..., lavozim) — davr boshlanishi;
      - xodimning hozirgi joyi — oxirgi arizasidagi bilan bir xil bo'lsa o'sha davr davom etadi, aks holda xodim yozuvi
        oxirgi o'zgargan kundan (date_edit).
    Texnikaning hozirgi egasi — boshlanish sanasi noma'lum (bo'sh).
    """
    Order = apps.get_model("main", "Order")
    Employee = apps.get_model("main", "Employee")
    Position = apps.get_model("main", "EmployeePosition")
    Technics = apps.get_model("main", "Technics")
    Holder = apps.get_model("main", "TechnicsHolder")

    names = {f: dict(apps.get_model("main", f.capitalize()).objects.values_list("id", "name")) for f in FIELDS}
    ids = [f"{f}_id" for f in FIELDS]
    now = timezone.now()

    if not Position.objects.exists():
        # xodim -> [[qiymatlar, boshlanish, oxirgi ko'rilgan], ...]
        segments = {}
        evidence = (Order.objects.filter(sender__isnull=False, sender_organization__isnull=False)
                    .order_by("date_creat", "id")
                    .values_list("sender_id", "date_creat", *(f"sender_{f}_id" for f in FIELDS)))
        for emp_id, when, *values in evidence.iterator(chunk_size=BATCH):
            values = tuple(values)
            segs = segments.setdefault(emp_id, [])
            last = segs[-1] if segs else None
            # Lavozimi noma'lum surat (0112 aniqlay olmagan): tashkilot va departament o'sha bo'lsa — yangi davr emas
            partial = values[3:] == (None, None, None)
            if last and (last[0] == values or (partial and last[0][0] == values[0] and last[0][2] == values[2])):
                last[2] = when
            else:
                segs.append([values, when, when])

        rows = []

        def add(emp_id, values, start, end):
            rows.append(Position(
                employee_id=emp_id, date_from=start, date_to=end, **dict(zip(ids, values)),
                **{f"{f}_name": names[f].get(v) or "" for f, v in zip(FIELDS, values)}))

        for emp_id, date_edit, *values in Employee.objects.values_list("id", "date_edit", *ids).iterator(chunk_size=BATCH):
            values = tuple(values)
            segs = segments.get(emp_id, [])
            changed_at = max([d for d in (date_edit, segs[-1][2] if segs else None) if d], default=now)
            if any(values):
                if not segs or segs[-1][0] != values:
                    segs = [*segs, [values, changed_at, changed_at]]
                end = None
            else:
                end = changed_at        # o'chirilgan (joyi tozalangan) xodim: oxirgi ma'lum davri yopiladi
            for i, (vals, start, _) in enumerate(segs):
                add(emp_id, vals, start, segs[i + 1][1] if i + 1 < len(segs) else end)
        Position.objects.bulk_create(rows, batch_size=BATCH)

    if not Holder.objects.exists():
        people = {pk: " ".join(p for p in parts if p) for pk, *parts in
                  Employee.objects.values_list("id", "last_name", "first_name", "father_name")}
        holders = []
        for tex_id, emp_id, dep, drt, div in Technics.objects.filter(is_active=True).values_list(
                "id", "employee_id", "department_id", "directorate_id", "division_id"):
            if emp_id or dep or drt or div:
                place = (names["department"].get(dep), names["directorate"].get(drt), names["division"].get(div))
                holders.append(Holder(
                    technics_id=tex_id, employee_id=emp_id, employee_name=people.get(emp_id, "") if emp_id else "",
                    department_id=dep, directorate_id=drt, division_id=div, place_name=" / ".join(p for p in place if p)))
        Holder.objects.bulk_create(holders, batch_size=BATCH)


class Migration(migrations.Migration):

    dependencies = [("main", "0114_employee_and_technics_history")]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
