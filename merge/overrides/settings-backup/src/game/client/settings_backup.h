#ifndef SETTINGS_BACKUP_H
#define SETTINGS_BACKUP_H

// تهيئة نظام حفظ الإعدادات
void InitSettingsBackup();

// حفظ جميع الإعدادات في الملف
void SaveAdvancedSettings();

// تحميل الإعدادات من الملف
void LoadAdvancedSettings();

// هل هذا الإعداد من إعدادات قائمة Advanced Options أو Timer؟
bool IsSavedAdvancedSetting(const char* name);

#endif // SETTINGS_BACKUP_H
