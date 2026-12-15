"""Phase 1 schema, step 3 of 3: drop what 0004 replaced and require a group."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('expenses', '0004_phase1_data'),
    ]

    operations = [
        migrations.DeleteModel(name='ExpenseSplit'),
        migrations.RemoveField(model_name='expense', name='payer'),
        migrations.AlterField(
            model_name='expense',
            name='group',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='expenses', to='expenses.group'),
        ),
        migrations.AlterField(
            model_name='settlement',
            name='group',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='settlements', to='expenses.group'),
        ),
    ]
