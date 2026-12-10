#ifndef SETTINGS_BACKUP_H
#define SETTINGS_BACKUP_H

// تهيئة نظام حفظ الإعدادات
void InitSettingsBackup();

// حفظ جميع الإعدادات في الملف
void SaveAdvancedSettings();

// تحميل الإعدادات من الملف
void LoadAdvancedSettings();

#endif // SETTINGS_BACKUP_H
