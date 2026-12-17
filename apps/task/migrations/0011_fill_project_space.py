from django.db import migrations
from django.db.models import Count


def fill_project_space(apps, schema_editor):
    """Köhnə project-lərin space-i task-larından tapılır (task → squad → space).

    Bir neçə space-də işlənən project: əsli task-ı ən çox olan space-də qalır, qalan hər space üçün
    surəti yaranır və o space-in task-ları (tarixçəsi ilə) surətə bağlanır.
    Task-ı olmayan project-in space-i bilinmir: boş qalır, silinmir.
    """
    Project = apps.get_model("task", "Project")
    Task = apps.get_model("task", "Task")
    HistoricalTask = apps.get_model("task", "HistoricalTask")

    for project in Project.objects.filter(space__isnull=True):
        space_ids = list(
            Task.objects.filter(project=project)
            .values("squad__space").annotate(n=Count("id")).order_by("-n", "squad__space")
            .values_list("squad__space", flat=True)
        )
        if not space_ids:
            continue
        project.space_id = space_ids[0]
        project.save(update_fields=["space"])
        for space_id in space_ids[1:]:
            copy = Project.objects.create(name=project.name, space_id=space_id)
            task_ids = list(Task.objects.filter(project=project, squad__space=space_id).values_list("id", flat=True))
            # update(): update_date dəyişmir, tarixçəyə yeni qeyd düşmür
            for start in range(0, len(task_ids), 500):
                chunk = task_ids[start:start + 500]
                Task.objects.filter(id__in=chunk).update(project=copy)
                HistoricalTask.objects.filter(id__in=chunk, project_id=project.id).update(project_id=copy.id)


class Migration(migrations.Migration):

    dependencies = [
        ('squads', '0005_fill_squad_members'),
        ('task', '0010_project_space'),
    ]

    operations = [
        migrations.RunPython(fill_project_space, migrations.RunPython.noop),
    ]
