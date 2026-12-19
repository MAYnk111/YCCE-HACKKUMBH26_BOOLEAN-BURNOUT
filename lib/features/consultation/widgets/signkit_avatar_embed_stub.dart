import 'package:flutter/material.dart';
import '../../../core/services/ai_backend_interfaces.dart';
import '../../../core/theme/cedalion_colors.dart';
import 'signkit_avatar_panel.dart';

Widget buildSignKitAvatarPlatformView({
  required String embedUrl,
  required SigningAvatarCommand? latestCommand,
  required String dialectLabel,
  ValueChanged<AvatarPlaybackProgress>? onProgressChanged,
}) {
  return Center(
    child: Text(
      latestCommand?.sourceText ?? 'Sign-Kit Avatar ($dialectLabel)',
      textAlign: TextAlign.center,
      maxLines: 2,
      overflow: TextOverflow.ellipsis,
      style: const TextStyle(
        color: CedalionColors.textOnDarkMuted,
        fontSize: 11,
      ),
    ),
  );
}
