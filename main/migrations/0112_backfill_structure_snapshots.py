from django.db import migrations

BATCH = 1000


def backfill(apps, schema_editor):
    """
    Mavjud yozuvlar uchun surat FAQAT xodim o'sha paytdan beri ko'chmagani aniq bo'lganda xodimning hozirgi
    ma'lumotidan to'ldiriladi. Aniqlab bo'lmasa bo'sh qoladi (taxmin qilinmaydi):
      - ariza yuboruvchisi: hozirgi tashkiloti va departamenti arizadagi surat bilan bir xil;
      - ariza bajaruvchisi: hozirgi hududi arizadagi surat bilan bir xil;
      - hujjat imzolovchisi/vakili/kelishuvchisi: xodim yozuvi hujjatdan keyin o'zgarmagan YOKI hozirgi tashkiloti
        hujjat tashkiloti (yoki unga bog'langan tashkilot), imzolovchi/vakil uchun yaratuvchining tashkiloti bilan bir xil.
    """
    Order = apps.get_model("main", "Order")
    Deed = apps.get_model("main", "Deed")
    DeedConsent = apps.get_model("main", "DeedConsent")
    Employee = apps.get_model("main", "Employee")
    Organization = apps.get_model("main", "Organization")

    emps = {
        e["id"]: e for e in Employee.objects.values(
            "id", "organization_id", "department_id", "directorate_id", "division_id", "rank_id", "region_id", "date_edit")
    }

    links = {}
    for org_id, other_id in Organization.linked.through.objects.values_list("from_organization_id", "to_organization_id"):
        links.setdefault(org_id, set()).add(other_id)

    def same_group(emp_org, org_id):
        return bool(emp_org and org_id) and (emp_org == org_id or emp_org in links.get(org_id, ()))

    def flush(model, objs, fields):
        if objs:
            model.objects.bulk_update(objs, fields, batch_size=BATCH)
        objs.clear()

    # ── Arizalar ──
    sender_fields = ["sender_directorate", "sender_division", "sender_rank"]
    pending = []
    qs = (Order.objects.filter(sender__isnull=False, sender_rank__isnull=True, sender_directorate__isnull=True,
                               sender_division__isnull=True)
          .exclude(sender_organization__isnull=True, sender_region__isnull=True, sender_department__isnull=True)
          .only("id", "sender_id", "sender_organization_id", "sender_department_id"))
    for o in qs.iterator(chunk_size=BATCH):
        e = emps.get(o.sender_id)
        if not e or e["organization_id"] != o.sender_organization_id or e["department_id"] != o.sender_department_id:
            continue
        o.sender_directorate_id, o.sender_division_id, o.sender_rank_id = (
            e["directorate_id"], e["division_id"], e["rank_id"])
        pending.append(o)
        if len(pending) >= BATCH:
            flush(Order, pending, sender_fields)
    flush(Order, pending, sender_fields)

    qs = (Order.objects.filter(receiver__isnull=False, receiver_region__isnull=False, receiver_rank__isnull=True)
          .only("id", "receiver_id", "receiver_region_id"))
    for o in qs.iterator(chunk_size=BATCH):
        e = emps.get(o.receiver_id)
        if not e or not e["rank_id"] or e["region_id"] != o.receiver_region_id:
            continue
        o.receiver_rank_id = e["rank_id"]
        pending.append(o)
        if len(pending) >= BATCH:
            flush(Order, pending, ["receiver_rank"])
    flush(Order, pending, ["receiver_rank"])

    # ── Hujjatlar ──
    def unchanged(e, deed, creator_org):
        if e["date_edit"] and deed.date_creat and e["date_edit"] <= deed.date_creat:
            return True
        org = e["organization_id"]
        return same_group(org, deed.organization_id) or bool(org and org == creator_org)

    deed_fields = ["sender_organization", "sender_rank", "receiver_organization", "receiver_rank"]
    qs = (Deed.objects.filter(sender_organization__isnull=True, receiver_organization__isnull=True)
          .only("id", "organization_id", "sender_id", "receiver_id", "user_id", "date_creat"))
    for d in qs.iterator(chunk_size=BATCH):
        creator = emps.get(d.user_id)
        creator_org = creator["organization_id"] if creator else None
        touched = False
        for role in ("sender", "receiver"):
            e = emps.get(getattr(d, f"{role}_id"))
            if e and e["organization_id"] and unchanged(e, d, creator_org):
                setattr(d, f"{role}_organization_id", e["organization_id"])
                setattr(d, f"{role}_rank_id", e["rank_id"])
                touched = True
        if touched:
            pending.append(d)
            if len(pending) >= BATCH:
                flush(Deed, pending, deed_fields)
    flush(Deed, pending, deed_fields)

    deed_org = dict(Deed.objects.values_list("id", "organization_id"))
    qs = (DeedConsent.objects.filter(employee__isnull=False, organization__isnull=True)
          .only("id", "deed_id", "employee_id", "date_creat"))
    for c in qs.iterator(chunk_size=BATCH):
        e = emps.get(c.employee_id)
        if not e or not e["organization_id"]:
            continue
        fresh = e["date_edit"] and c.date_creat and e["date_edit"] <= c.date_creat
        if not (fresh or same_group(e["organization_id"], deed_org.get(c.deed_id))):
            continue
        c.organization_id, c.rank_id = e["organization_id"], e["rank_id"]
        pending.append(c)
        if len(pending) >= BATCH:
            flush(DeedConsent, pending, ["organization", "rank"])
    flush(DeedConsent, pending, ["organization", "rank"])


class Migration(migrations.Migration):

    dependencies = [
        ("main", "0111_structure_snapshots"),
    ]

    operations = [
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
