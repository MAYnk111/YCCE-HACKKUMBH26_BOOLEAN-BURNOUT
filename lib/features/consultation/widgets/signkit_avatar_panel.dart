import 'package:flutter/material.dart';
import '../../../core/services/ai_backend_interfaces.dart';
import '../../../core/theme/cedalion_colors.dart';

import 'signkit_avatar_embed_stub.dart'
    if (dart.library.js_interop) 'signkit_avatar_embed_web.dart'
    if (dart.library.io) 'signkit_avatar_embed_io.dart';

/// Role-appropriate 3D Sign-Kit avatar embed inside `LiveConsultationScreen`.
class SignKitAvatarPanel extends StatelessWidget {
  const SignKitAvatarPanel({
    super.key,
    required this.embedUrl,
    required this.latestCommand,
    required this.speedMultiplier,
    required this.dialectLabel,
    required this.onCycleSpeed,
  });

  final String embedUrl;
  final SigningAvatarCommand? latestCommand;
  final double speedMultiplier;
  final String dialectLabel;
  final VoidCallback onCycleSpeed;

  @override
  Widget build(BuildContext context) {
    final hasEmbed = embedUrl.isNotEmpty;
    final hasSpell = latestCommand?.hasFingerspelling ?? false;
    final caption = latestCommand?.sourceText ?? '';

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            const Icon(
              Icons.accessibility_new_rounded,
              size: 16,
              color: CedalionColors.goldAccent,
            ),
            const SizedBox(width: 6),
            Expanded(
              child: Text(
                hasSpell ? '3D Avatar (English Fingerspelling)' : '3D Signing Avatar',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  color: CedalionColors.cream,
                  fontSize: 11.5,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            InkWell(
              onTap: onCycleSpeed,
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                decoration: BoxDecoration(
                  color: CedalionColors.darkSurface,
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: CedalionColors.darkBorder),
                ),
                child: Text(
                  '${speedMultiplier}x',
                  style: const TextStyle(
                    color: CedalionColors.goldAccent,
                    fontSize: 10.5,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 6),
        Expanded(
          child: ClipRRect(
            borderRadius: BorderRadius.circular(12),
            child: Container(
              width: double.infinity,
              color: const Color(0xFF0A1310),
              child: hasEmbed
                  ? buildSignKitAvatarPlatformView(
                      embedUrl: embedUrl,
                      latestCommand: latestCommand,
                      dialectLabel: dialectLabel,
                    )
                  : Center(
                      child: Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 8),
                        child: Text(
                          caption.isNotEmpty
                              ? caption
                              : 'Sign Kit / FastAPI bridge ready ($dialectLabel ${speedMultiplier}x).',
                          textAlign: TextAlign.center,
                          maxLines: 3,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            color: CedalionColors.textOnDarkMuted,
                            fontSize: 11,
                            height: 1.3,
                          ),
                        ),
                      ),
                    ),
            ),
          ),
        ),
      ],
    );
  }
}
