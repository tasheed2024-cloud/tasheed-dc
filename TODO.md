# TODO - Tasheed 2027

## تشغيل البرنامج (Run)
- [ ] التأكد من تثبيت المتطلبات (requirements) أو تثبيت باقات Flask المطلوبة
- [ ] تشغيل التطبيق عبر run_blackbox.bat أو `python app.py`
- [ ] فتح المتصفح على: http://localhost:5000
- [ ] تسجيل الدخول باستخدام admin / admin (إن لم يكن موجوداً)
- [ ] التأكد من مسار حفظ الملفات: uploads/

## مركز الرفع (Upload Center)
- [x] إضافة صفحة `templates/upload.html`
- [ ] إضافة أي CSS مخصص (إن احتجنا)
- [ ] اختبار الرفع `/upload` ورفع ملف/ملفات

## Backup كامل (نسخة متكاملة)
- [ ] تشغيل السكربت: `E:\Tasheed 2027\backup_all.bat`
- [ ] سيُنشئ ZIP كامل للمجلد `E:\Tasheed 2027\` داخل `E:\Tasheed 2027\backups`

## صلاحيات الأقسام حسب المستخدم
- [ ] إضافة جدول صلاحيات user->department
- [ ] إضافة UI في إدارة المستخدمين لتحديد الأقسام المسموحة
- [ ] تفعيل فلترة الوصول في pages: /dept, /qetaa, /dc, /enshaei, /mekteb, dashboard
- [ ] اختبار صلاحيات admin فقط يراها كلها



