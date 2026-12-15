"""Phase 1 schema, step 1 of 3: add the new tables and columns, keeping the old ones.

0004 copies existing data into the new shape; 0005 drops what it replaced.
Kept as three migrations so data changes never share a transaction with
ALTER TABLE on the same rows (PostgreSQL refuses that).
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import expenses.models


def user_fk(**kwargs):
    return models.ForeignKey(to=settings.AUTH_USER_MODEL, **kwargs)


class Migration(migrations.Migration):

    dependencies = [
        ('expenses', '0002_group_created_by_staged_uploaded_by'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # --- Identity ---------------------------------------------------------
        migrations.CreateModel(
            name='Profile',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('display_name', models.CharField(blank=True, max_length=100)),
                ('is_placeholder', models.BooleanField(default=False)),
                ('default_currency', models.CharField(default='INR', max_length=3)),
                ('user', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='profile', to=settings.AUTH_USER_MODEL)),
            ],
        ),

        # --- Groups -----------------------------------------------------------
        migrations.AddField(
            model_name='group',
            name='base_currency',
            field=models.CharField(default='INR', max_length=3),
        ),
        migrations.AddField(
            model_name='group',
            name='simplify_debts',
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name='group',
            name='updated_at',
            field=models.DateTimeField(auto_now=True),
        ),
        migrations.AddField(
            model_name='group',
            name='deleted_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RenameModel('GroupMember', 'GroupMembership'),
        migrations.RenameField('groupmembership', 'joined_date', 'joined_on'),
        migrations.RenameField('groupmembership', 'left_date', 'left_on'),
        migrations.AddField(
            model_name='groupmembership',
            name='role',
            field=models.CharField(choices=[('ADMIN', 'Admin'), ('MEMBER', 'Member')], default='MEMBER', max_length=10),
        ),
        migrations.AddField(
            model_name='groupmembership',
            name='created_at',
            field=models.DateTimeField(auto_now_add=True),
        ),
        migrations.AlterField(
            model_name='groupmembership',
            name='group',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='memberships', to='expenses.group'),
        ),
        migrations.AlterField(
            model_name='groupmembership',
            name='user',
            field=user_fk(on_delete=django.db.models.deletion.PROTECT, related_name='group_memberships'),
        ),
        migrations.AlterModelOptions(
            name='groupmembership',
            options={'ordering': ['joined_on', 'id']},
        ),
        migrations.CreateModel(
            name='GroupInvite',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('token', models.CharField(default=expenses.models.new_invite_token, max_length=64, unique=True)),
                ('expires_at', models.DateTimeField()),
                ('used_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('group', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='invites', to='expenses.group')),
                ('created_by', user_fk(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='invites_created')),
                ('used_by', user_fk(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='invites_used')),
            ],
        ),

        # --- Import (created first: the ledger points at ImportRow) -------------
        migrations.CreateModel(
            name='ImportBatch',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('filename', models.CharField(max_length=255)),
                ('file_sha256', models.CharField(db_index=True, max_length=64)),
                ('status', models.CharField(choices=[('REVIEW', 'In review'), ('COMMITTED', 'Committed'), ('DISCARDED', 'Discarded')], default='REVIEW', max_length=10)),
                ('meta', models.JSONField(blank=True, default=dict)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('committed_at', models.DateTimeField(blank=True, null=True)),
                ('group', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='import_batches', to='expenses.group')),
                ('uploaded_by', user_fk(on_delete=django.db.models.deletion.PROTECT, related_name='import_batches')),
                ('committed_by', user_fk(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='import_batches_committed')),
            ],
        ),
        migrations.CreateModel(
            name='ImportRow',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('line_number', models.PositiveIntegerField()),
                ('raw', models.JSONField(help_text='The original cells exactly as read.')),
                ('parsed', models.JSONField(default=dict, help_text="The importer's normalised reading.")),
                ('anomalies', models.JSONField(blank=True, default=list)),
                ('status', models.CharField(choices=[('CLEAN', 'Clean'), ('NEEDS_REVIEW', 'Needs review'), ('APPROVED', 'Approved'), ('REJECTED', 'Rejected'), ('COMMITTED', 'Committed')], default='CLEAN', max_length=15)),
                ('resolution', models.JSONField(blank=True, help_text='The final values approved.', null=True)),
                ('resolved_at', models.DateTimeField(blank=True, null=True)),
                ('batch', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='rows', to='expenses.importbatch')),
                ('duplicate_of', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='possible_duplicates', to='expenses.importrow')),
                ('resolved_by', user_fk(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='import_rows_resolved')),
            ],
            options={
                'ordering': ['line_number'],
                'constraints': [models.UniqueConstraint(fields=('batch', 'line_number'), name='unique_line_per_batch')],
            },
        ),
        migrations.CreateModel(
            name='NameAlias',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('raw_name', models.CharField(help_text='Trimmed and lowercased.', max_length=255)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('group', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='name_aliases', to='expenses.group')),
                ('user', user_fk(on_delete=django.db.models.deletion.PROTECT, related_name='name_aliases')),
                ('created_by', user_fk(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='name_aliases_created')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('group', 'raw_name'), name='unique_alias_per_group')],
            },
        ),

        # --- Ledger -----------------------------------------------------------
        migrations.AddField(
            model_name='expense',
            name='notes',
            field=models.TextField(blank=True, default=''),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='expense',
            name='fx_rate',
            field=models.DecimalField(decimal_places=8, default=1, max_digits=18),
        ),
        migrations.AddField(
            model_name='expense',
            name='source',
            field=models.CharField(choices=[('MANUAL', 'Entered by hand'), ('IMPORT', 'Imported')], default='MANUAL', max_length=10),
        ),
        migrations.AddField(
            model_name='expense',
            name='import_row',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='expenses', to='expenses.importrow'),
        ),
        migrations.AddField(
            model_name='expense',
            name='created_by',
            field=user_fk(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='expenses_created'),
        ),
        migrations.AddField(
            model_name='expense',
            name='updated_at',
            field=models.DateTimeField(auto_now=True),
        ),
        migrations.AddField(
            model_name='expense',
            name='deleted_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name='expense',
            name='date',
            field=models.DateField(help_text='When the expense happened, not when it was entered.'),
        ),
        migrations.AlterField(
            model_name='expense',
            name='split_type',
            field=models.CharField(choices=[('EQUAL', 'Equal'), ('EXACT', 'Exact amounts'), ('PERCENTAGE', 'Percentage'), ('SHARES', 'Shares')], default='EQUAL', max_length=15),
        ),
        migrations.CreateModel(
            name='ExpenseShare',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('paid_amount', models.DecimalField(decimal_places=2, default=0, max_digits=12)),
                ('owed_amount', models.DecimalField(decimal_places=2, default=0, max_digits=12)),
                ('split_input', models.DecimalField(blank=True, decimal_places=4, max_digits=12, null=True)),
                ('expense', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='shares', to='expenses.expense')),
                ('user', user_fk(on_delete=django.db.models.deletion.PROTECT, related_name='expense_shares')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('expense', 'user'), name='unique_share_per_user')],
            },
        ),
        migrations.RenameField('settlement', 'payer', 'from_user'),
        migrations.RenameField('settlement', 'payee', 'to_user'),
        migrations.AlterField(
            model_name='settlement',
            name='from_user',
            field=user_fk(on_delete=django.db.models.deletion.PROTECT, related_name='settlements_paid'),
        ),
        migrations.AlterField(
            model_name='settlement',
            name='to_user',
            field=user_fk(on_delete=django.db.models.deletion.PROTECT, related_name='settlements_received'),
        ),
        migrations.AddField(
            model_name='settlement',
            name='fx_rate',
            field=models.DecimalField(decimal_places=8, default=1, max_digits=18),
        ),
        migrations.AddField(
            model_name='settlement',
            name='note',
            field=models.TextField(blank=True, default=''),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='settlement',
            name='source',
            field=models.CharField(choices=[('MANUAL', 'Entered by hand'), ('IMPORT', 'Imported')], default='MANUAL', max_length=10),
        ),
        migrations.AddField(
            model_name='settlement',
            name='import_row',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='settlements', to='expenses.importrow'),
        ),
        migrations.AddField(
            model_name='settlement',
            name='created_by',
            field=user_fk(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='settlements_created'),
        ),
        migrations.AddField(
            model_name='settlement',
            name='created_at',
            field=models.DateTimeField(auto_now_add=True),
        ),
        migrations.AddField(
            model_name='settlement',
            name='updated_at',
            field=models.DateTimeField(auto_now=True),
        ),
        migrations.AddField(
            model_name='settlement',
            name='deleted_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name='FxRate',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('from_currency', models.CharField(max_length=3)),
                ('to_currency', models.CharField(max_length=3)),
                ('date', models.DateField()),
                ('rate', models.DecimalField(decimal_places=8, max_digits=18)),
                ('source', models.CharField(default='manual', max_length=100)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('from_currency', 'to_currency', 'date'), name='unique_rate_per_day')],
            },
        ),

        # --- Audit ------------------------------------------------------------
        migrations.CreateModel(
            name='ActivityEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('verb', models.CharField(choices=[('CREATED', 'Created'), ('UPDATED', 'Updated'), ('DELETED', 'Deleted'), ('RESTORED', 'Restored'), ('IMPORTED', 'Imported')], max_length=10)),
                ('target_type', models.CharField(max_length=30)),
                ('target_id', models.PositiveBigIntegerField(blank=True, null=True)),
                ('summary', models.CharField(blank=True, max_length=255)),
                ('before', models.JSONField(blank=True, null=True)),
                ('after', models.JSONField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('group', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='activity', to='expenses.group')),
                ('actor', user_fk(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='activity')),
            ],
            options={'ordering': ['-created_at', '-id']},
        ),
    ]
