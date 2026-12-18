class EmergencyContact {
  const EmergencyContact({
    required this.id,
    required this.name,
    required this.relation,
    required this.phone,
    this.notifyOnSos = true,
  });

  final String id;
  final String name;
  final String relation;
  final String phone;
  final bool notifyOnSos;

  EmergencyContact copyWith({bool? notifyOnSos}) {
    return EmergencyContact(
      id: id,
      name: name,
      relation: relation,
      phone: phone,
      notifyOnSos: notifyOnSos ?? this.notifyOnSos,
    );
  }
}

enum NotificationCategory {
  appointment('Appointment'),
  smartMemo('Smart Care Memo'),
  medication('Medication'),
  doctorAccess('Doctor Access');

  const NotificationCategory(this.label);
  final String label;
}

class AppNotificationItem {
  const AppNotificationItem({
    required this.id,
    required this.title,
    required this.body,
    required this.category,
    required this.timeLabel,
    this.isRead = false,
    this.actionRoute,
  });

  final String id;
  final String title;
  final String body;
  final NotificationCategory category;
  final String timeLabel;
  final bool isRead;
  final String? actionRoute;

  AppNotificationItem copyWith({bool? isRead}) {
    return AppNotificationItem(
      id: id,
      title: title,
      body: body,
      category: category,
      timeLabel: timeLabel,
      isRead: isRead ?? this.isRead,
      actionRoute: actionRoute,
    );
  }
}

class UserProfile {
  const UserProfile({
    required this.name,
    required this.age,
    required this.bloodGroup,
    required this.phone,
    required this.email,
    required this.allergies,
    required this.chronicConditions,
    required this.emergencyContacts,
    this.consentCloudSync = false,
    this.consentAiCaptions = true,
    this.consentFamilyShare = true,
  });

  final String name;
  final int age;
  final String bloodGroup;
  final String phone;
  final String email;
  final List<String> allergies;
  final List<String> chronicConditions;
  final List<EmergencyContact> emergencyContacts;
  final bool consentCloudSync;
  final bool consentAiCaptions;
  final bool consentFamilyShare;

  UserProfile copyWith({
    String? name,
    int? age,
    String? bloodGroup,
    String? phone,
    String? email,
    List<String>? allergies,
    List<String>? chronicConditions,
    List<EmergencyContact>? emergencyContacts,
    bool? consentCloudSync,
    bool? consentAiCaptions,
    bool? consentFamilyShare,
  }) {
    return UserProfile(
      name: name ?? this.name,
      age: age ?? this.age,
      bloodGroup: bloodGroup ?? this.bloodGroup,
      phone: phone ?? this.phone,
      email: email ?? this.email,
      allergies: allergies ?? this.allergies,
      chronicConditions: chronicConditions ?? this.chronicConditions,
      emergencyContacts: emergencyContacts ?? this.emergencyContacts,
      consentCloudSync: consentCloudSync ?? this.consentCloudSync,
      consentAiCaptions: consentAiCaptions ?? this.consentAiCaptions,
      consentFamilyShare: consentFamilyShare ?? this.consentFamilyShare,
    );
  }
}
