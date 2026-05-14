# خطوات تنفيذ صلاحيات الأقسام حسب المستخدم

1) تعديل app.py
- إضافة Model جديد: user_dept_permission
- إضافة helper: get_allowed_dept_ids(current_user)
- إضافة migration داخل app context (create_all + إنشاء جدول جديد عند الحاجة)

2) تعديل templates/admin_users.html
- إضافة Multi-select للأقسام داخل شاشة إدارة المستخدمين
- إضافة submit ضمن action جديد لتخزين الصلاحيات

3) تعديل route /admin/users في app.py
- استلام department ids وصنع/تحديث entries في user_dept_permission

4) تعديل صفحات العرض
- /dept: رفض 403 أو redirect إذا dept غير مسموح للمستخدم
- /qetaa/<dept>/<qetaa_id>: رفض إذا dept غير مسموح
- /dc/<qetaa_id>, /enshaei, /mekteb: إخفاء/empty للأقسام غير مسموحة
- /dashboard: فلترة ملفات حسب صلاحيات الأقسام (مع بقاء منطق uploaded_by إن رغبت)

5) اختبار
- admin يرى كل الأقسام
- user يرى فقط الأقسام المحددة
- تأكيد منع الوصول المباشر عبر URL

