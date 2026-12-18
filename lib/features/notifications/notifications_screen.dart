import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/user_profile.dart';
import '../../shared/providers/app_providers.dart';

class NotificationsScreen extends ConsumerStatefulWidget {
  const NotificationsScreen({super.key});

  @override
  ConsumerState<NotificationsScreen> createState() =>
      _NotificationsScreenState();
}

class _NotificationsScreenState extends ConsumerState<NotificationsScreen> {
  NotificationCategory? _selectedFilter;

  @override
  Widget build(BuildContext context) {
    final all = ref.watch(notificationsProvider);
    final items = _selectedFilter == null
        ? all
        : all.where((n) => n.category == _selectedFilter).toList();

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      appBar: AppBar(
        title: const Text('Notifications'),
        actions: [
          TextButton(
            onPressed: () =>
                ref.read(notificationsProvider.notifier).markAllRead(),
            child: const Text(
              'Mark all read',
              style: TextStyle(color: CedalionColors.goldAccent),
            ),
          ),
        ],
      ),
      body: Column(
        children: [
          SizedBox(
            height: 46,
            child: ListView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(horizontal: 16),
              children: [
                Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: FilterChip(
                    label: const Text('All'),
                    selected: _selectedFilter == null,
                    selectedColor: CedalionColors.primary,
                    onSelected: (_) => setState(() => _selectedFilter = null),
                  ),
                ),
                for (final cat in NotificationCategory.values)
                  Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: FilterChip(
                      label: Text(cat.label),
                      selected: _selectedFilter == cat,
                      selectedColor: CedalionColors.primary,
                      onSelected: (_) => setState(() => _selectedFilter = cat),
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(height: 10),
          Expanded(
            child: ListView.separated(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 28),
              itemCount: items.length,
              separatorBuilder: (_, _) => const SizedBox(height: 10),
              itemBuilder: (context, index) {
                final item = items[index];
                return InkWell(
                  borderRadius: BorderRadius.circular(20),
                  onTap: () {
                    ref.read(notificationsProvider.notifier).markAsRead(item.id);
                    if (item.actionRoute != null) {
                      context.go(item.actionRoute!);
                    }
                  },
                  child: CedalionCreamCard(
                    color: item.isRead
                        ? CedalionColors.cardSurfaceSoft
                        : CedalionColors.cardSurface,
                    padding: const EdgeInsets.all(14),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Container(
                          width: 40,
                          height: 40,
                          decoration: BoxDecoration(
                            color: CedalionColors.primary.withValues(alpha: 0.12),
                            borderRadius: BorderRadius.circular(12),
                          ),
                          child: Icon(
                            _iconFor(item.category),
                            color: CedalionColors.primary,
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Row(
                                children: [
                                  Expanded(
                                    child: Text(
                                      item.title,
                                      style: CedalionTypography.bodySans(
                                        fontSize: 14.5,
                                        color: CedalionColors.textOnLight,
                                        fontWeight: FontWeight.w700,
                                      ),
                                    ),
                                  ),
                                  if (!item.isRead)
                                    Container(
                                      width: 8,
                                      height: 8,
                                      decoration: const BoxDecoration(
                                        color: CedalionColors.emergencyRed,
                                        shape: BoxShape.circle,
                                      ),
                                    ),
                                ],
                              ),
                              const SizedBox(height: 4),
                              Text(
                                item.body,
                                style: CedalionTypography.bodySans(
                                  fontSize: 12.8,
                                  color: CedalionColors.textOnLightMuted,
                                ),
                              ),
                              const SizedBox(height: 6),
                              Text(
                                '${item.category.label} • ${item.timeLabel}',
                                style: CedalionTypography.bodySans(
                                  fontSize: 11,
                                  color: CedalionColors.primary,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),
                );
              },
            ),
          ),
        ],
      ),
    );
  }

  IconData _iconFor(NotificationCategory category) {
    return switch (category) {
      NotificationCategory.appointment => Icons.calendar_today_rounded,
      NotificationCategory.smartMemo => Icons.auto_awesome_outlined,
      NotificationCategory.medication => Icons.medication_outlined,
      NotificationCategory.doctorAccess => Icons.verified_user_outlined,
    };
  }
}
