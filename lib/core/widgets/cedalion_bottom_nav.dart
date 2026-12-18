import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../theme/cedalion_colors.dart';

class CedalionNavDestination {
  const CedalionNavDestination({
    required this.label,
    required this.icon,
    required this.activeIcon,
  });

  final String label;
  final IconData icon;
  final IconData activeIcon;
}

/// Custom 4-destination bottom navigation bar matching the approved reference:
/// dark forest-charcoal surface, golden active pill indicator, haptic feedback.
class CedalionBottomNavBar extends StatelessWidget {
  const CedalionBottomNavBar({
    super.key,
    required this.currentIndex,
    required this.onTap,
    this.reducedMotion = false,
    this.hapticEnabled = true,
  });

  final int currentIndex;
  final ValueChanged<int> onTap;
  final bool reducedMotion;
  final bool hapticEnabled;

  static const List<CedalionNavDestination> destinations = [
    CedalionNavDestination(
      label: 'Home',
      icon: Icons.home_outlined,
      activeIcon: Icons.home_rounded,
    ),
    CedalionNavDestination(
      label: 'Consult',
      icon: Icons.videocam_outlined,
      activeIcon: Icons.videocam_rounded,
    ),
    CedalionNavDestination(
      label: 'Care Board',
      icon: Icons.folder_copy_outlined,
      activeIcon: Icons.folder_copy_rounded,
    ),
    CedalionNavDestination(
      label: 'Health Hub',
      icon: Icons.hub_outlined,
      activeIcon: Icons.hub_rounded,
    ),
  ];

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: const BoxDecoration(
        color: CedalionColors.navBarSurface,
        border: Border(
          top: BorderSide(
            color: CedalionColors.goldBorderSubtle,
            width: 0.9,
          ),
        ),
      ),
      child: SafeArea(
        top: false,
        child: SizedBox(
          height: 68,
          child: Row(
            children: List.generate(destinations.length, (index) {
              final item = destinations[index];
              final isActive = index == currentIndex;
              return Expanded(
                child: Semantics(
                  label: '${item.label} tab',
                  selected: isActive,
                  button: true,
                  child: InkWell(
                    onTap: () {
                      if (hapticEnabled) {
                        HapticFeedback.selectionClick();
                      }
                      onTap(index);
                    },
                    splashColor: CedalionColors.goldAccent.withValues(alpha: 0.14),
                    highlightColor: Colors.transparent,
                    child: Column(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        AnimatedContainer(
                          duration: reducedMotion
                              ? Duration.zero
                              : const Duration(milliseconds: 220),
                          curve: Curves.easeOutCubic,
                          padding: const EdgeInsets.symmetric(
                            horizontal: 16,
                            vertical: 6,
                          ),
                          decoration: BoxDecoration(
                            color: isActive
                                ? CedalionColors.goldAccent
                                    .withValues(alpha: 0.18)
                                : Colors.transparent,
                            borderRadius: BorderRadius.circular(14),
                            border: isActive
                                ? Border.all(
                                    color: CedalionColors.goldAccent
                                        .withValues(alpha: 0.45),
                                    width: 0.9,
                                  )
                                : null,
                          ),
                          child: Icon(
                            isActive ? item.activeIcon : item.icon,
                            size: 22,
                            color: isActive
                                ? CedalionColors.goldAccent
                                : CedalionColors.textOnDarkMuted,
                          ),
                        ),
                        const SizedBox(height: 3),
                        Text(
                          item.label,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight:
                                isActive ? FontWeight.w700 : FontWeight.w500,
                            color: isActive
                                ? CedalionColors.goldAccent
                                : CedalionColors.textOnDarkMuted,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              );
            }),
          ),
        ),
      ),
    );
  }
}
