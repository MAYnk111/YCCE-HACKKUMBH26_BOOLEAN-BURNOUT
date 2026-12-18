import 'package:flutter/material.dart';

enum ConditionCategory {
  cardiac('Cardiac', Color(0xFFD64040)),
  metabolic('Metabolic / Diabetes', Color(0xFF4E9A74)),
  hematology('Blood / Thyroid', Color(0xFFC76D4B)),
  respiratory('Respiratory', Color(0xFF3A7D7C)),
  none('No Reported Conditions', Color(0xFF8CA58E));

  const ConditionCategory(this.label, this.color);
  final String label;
  final Color color;
}

class FamilyMember {
  const FamilyMember({
    required this.id,
    required this.name,
    required this.relation,
    required this.generation,
    required this.age,
    required this.bloodGroup,
    required this.reportedConditions,
    required this.conditionCategory,
    required this.consentVisible,
    this.parentIds = const [],
    this.initials = 'FM',
    this.avatarBg = const Color(0xFF284B3E),
    this.notes,
    this.isSelf = false,
    this.isDemoData = true,
  });

  final String id;
  final String name;
  final String relation;
  final int generation; // 0 = grandparents, 1 = parents, 2 = self/siblings
  final int age;
  final String bloodGroup;
  final List<String> reportedConditions;
  final ConditionCategory conditionCategory;
  final bool consentVisible;
  final List<String> parentIds;
  final String initials;
  final Color avatarBg;
  final String? notes;
  final bool isSelf;
  final bool isDemoData;

  FamilyMember copyWith({
    String? name,
    String? relation,
    int? age,
    String? bloodGroup,
    List<String>? reportedConditions,
    ConditionCategory? conditionCategory,
    bool? consentVisible,
    String? notes,
  }) {
    return FamilyMember(
      id: id,
      name: name ?? this.name,
      relation: relation ?? this.relation,
      generation: generation,
      age: age ?? this.age,
      bloodGroup: bloodGroup ?? this.bloodGroup,
      reportedConditions: reportedConditions ?? this.reportedConditions,
      conditionCategory: conditionCategory ?? this.conditionCategory,
      consentVisible: consentVisible ?? this.consentVisible,
      parentIds: parentIds,
      initials: initials,
      avatarBg: avatarBg,
      notes: notes ?? this.notes,
      isSelf: isSelf,
      isDemoData: isDemoData,
    );
  }
}
