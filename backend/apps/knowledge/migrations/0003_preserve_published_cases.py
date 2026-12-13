from django.db import migrations


def preserve_cases(apps, schema_editor):
    cases = apps.get_model("knowledge", "RepairCase").objects.using(schema_editor.connection.alias)
    revisions = apps.get_model("knowledge", "RepairCaseRevision").objects.using(
        schema_editor.connection.alias
    )
    for case in cases.filter(published_revision__isnull=True).iterator():
        revision, _ = revisions.get_or_create(
            case_id=case.pk,
            version=1,
            defaults={
                "state": "published",
                "symptom": case.symptom,
                "cause": case.cause,
                "action": case.action,
                "outcome": case.outcome,
                "source": "Подтверждённый ремонт",
                "author_id": case.published_by_id,
                "reviewer_id": case.published_by_id,
                "published_at": case.published_at,
            },
        )
        cases.filter(pk=case.pk).update(published_revision_id=revision.pk)


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0002_repaircaserevision_repaircasefile_and_more")]
    operations = [migrations.RunPython(preserve_cases, migrations.RunPython.noop)]
