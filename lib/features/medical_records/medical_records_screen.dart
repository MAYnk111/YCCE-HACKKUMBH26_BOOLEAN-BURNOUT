import 'dart:io';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:image_picker/image_picker.dart';
import '../../core/animations/cedalion_animations.dart';
import '../../core/services/interfaces.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/medical_record.dart';
import '../../shared/providers/app_providers.dart';

class MedicalRecordsScreen extends ConsumerStatefulWidget {
  const MedicalRecordsScreen({super.key});

  @override
  ConsumerState<MedicalRecordsScreen> createState() =>
      _MedicalRecordsScreenState();
}

class _MedicalRecordsScreenState extends ConsumerState<MedicalRecordsScreen> {
  final ImagePicker _imagePicker = ImagePicker();
  DocumentCategory? _filterCategory;
  bool _simulateErrorNext = false;

  Future<void> _pickPdf() async {
    try {
      final result = await FilePicker.platform.pickFiles(
        type: FileType.custom,
        allowedExtensions: ['pdf'],
        withData: false,
      );
      if (result == null || result.files.isEmpty) return;
      final file = result.files.first;
      if (!mounted) return;
      await _confirmAndStageFile(
        fileName: file.name,
        byteSize: file.size,
        localPath: kIsWeb ? null : file.path,
        isPdf: true,
      );
    } catch (e) {
      if (!mounted) return;
      _showFriendlyError('Could not open PDF picker on this platform ($e).');
    }
  }

  Future<void> _pickGalleryImage() async {
    try {
      final xFile = await _imagePicker.pickImage(source: ImageSource.gallery);
      if (xFile == null) return;
      final bytes = await xFile.length();
      if (!mounted) return;
      await _confirmAndStageFile(
        fileName: xFile.name,
        byteSize: bytes,
        localPath: kIsWeb ? null : xFile.path,
        isImage: true,
      );
    } catch (e) {
      if (!mounted) return;
      _showFriendlyError('Image selection unavailable on this device ($e).');
    }
  }

  Future<void> _captureCamera() async {
    try {
      final xFile = await _imagePicker.pickImage(source: ImageSource.camera);
      if (xFile == null) return;
      final bytes = await xFile.length();
      if (!mounted) return;
      await _confirmAndStageFile(
        fileName: xFile.name,
        byteSize: bytes,
        localPath: kIsWeb ? null : xFile.path,
        isImage: true,
      );
    } catch (e) {
      if (!mounted) return;
      _showFriendlyError(
        'Camera capture is unavailable in this environment; try Gallery or PDF selection.',
      );
    }
  }

  Future<void> _stageDemoSample() async {
    await _confirmAndStageFile(
      fileName: 'Sample_Abdominal_Scan_Demo.pdf',
      byteSize: 482300,
      isPdf: true,
    );
  }

  Future<void> _confirmAndStageFile({
    required String fileName,
    required int byteSize,
    String? localPath,
    bool isImage = false,
    bool isPdf = false,
  }) async {
    DocumentCategory chosenCategory = DocumentCategory.labReport;

    final confirmed = await showCedalionBottomSheet<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheetState) {
          final kb = (byteSize / 1024).toStringAsFixed(1);
          return Padding(
            padding: const EdgeInsets.fromLTRB(20, 14, 20, 26),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Confirm Local Document Staging',
                  style: CedalionTypography.serifTitle(
                    fontSize: 20,
                    color: CedalionColors.cream,
                  ),
                ),
                const SizedBox(height: 8),
                Container(
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: CedalionColors.darkSurfaceElevated,
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(color: CedalionColors.darkBorder),
                  ),
                  child: Row(
                    children: [
                      Icon(
                        isImage
                            ? Icons.image_outlined
                            : Icons.picture_as_pdf_outlined,
                        color: CedalionColors.goldAccent,
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              fileName,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(
                                color: CedalionColors.cream,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            Text(
                              '$kb KB • Local demo only (no cloud upload)',
                              style: const TextStyle(
                                color: CedalionColors.textOnDarkMuted,
                                fontSize: 12,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 12),
                const Text(
                  'Document Category',
                  style: TextStyle(
                    color: CedalionColors.goldAccent,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final cat in DocumentCategory.values)
                      ChoiceChip(
                        label: Text(cat.label),
                        selected: chosenCategory == cat,
                        selectedColor: CedalionColors.primary,
                        onSelected: (_) =>
                            setSheetState(() => chosenCategory = cat),
                      ),
                  ],
                ),
                const SizedBox(height: 16),
                SizedBox(
                  width: double.infinity,
                  child: ElevatedButton.icon(
                    onPressed: () => Navigator.pop(ctx, true),
                    icon: const Icon(Icons.check_circle_outline),
                    label: const Text('Confirm & Stage Locally'),
                  ),
                ),
              ],
            ),
          );
        },
      ),
    );

    if (confirmed == true && mounted) {
      final failFirst = _simulateErrorNext;
      if (_simulateErrorNext) {
        setState(() => _simulateErrorNext = false);
      }
      await ref.read(medicalRecordsProvider.notifier).addLocalDocument(
            fileName: fileName,
            fileSizeBytes: byteSize,
            category: chosenCategory,
            localPath: localPath,
            isImage: isImage,
            isPdf: isPdf,
            simulateFailureFirst: failFirst,
          );
    }
  }

  void _showFriendlyError(String msg) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        backgroundColor: CedalionColors.emergencyRed,
        content: Text(msg),
      ),
    );
  }

  void _openPreview(MedicalRecordItem item) {
    showDialog<void>(
      context: context,
      builder: (dCtx) => AlertDialog(
        backgroundColor: CedalionColors.darkSurface,
        title: Text(
          item.fileName,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
        ),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            CedalionStatusPill(
              label: item.isLocalDemoFile
                  ? 'Local Demonstration File • Not Uploaded'
                  : 'Clinical Record',
              icon: Icons.lock_outline_rounded,
            ),
            const SizedBox(height: 12),
            if (item.isImage &&
                item.localPath != null &&
                !kIsWeb &&
                File(item.localPath!).existsSync())
              ClipRRect(
                borderRadius: BorderRadius.circular(12),
                child: Image.file(
                  File(item.localPath!),
                  height: 190,
                  width: double.infinity,
                  fit: BoxFit.cover,
                ),
              )
            else
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(14),
                decoration: BoxDecoration(
                  color: CedalionColors.darkSurfaceElevated,
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Row(
                  children: [
                    Icon(
                      item.isPdf
                          ? Icons.picture_as_pdf_rounded
                          : Icons.description_outlined,
                      color: CedalionColors.goldAccent,
                      size: 32,
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Text(
                        '${item.category.label}\n${item.formattedSize} • ${item.dateLabel}',
                        style: const TextStyle(
                          color: CedalionColors.cream,
                          fontSize: 13,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            if (item.summary != null) ...[
              const SizedBox(height: 10),
              Text(
                item.summary!,
                style: const TextStyle(
                  color: CedalionColors.textOnDarkMuted,
                  fontSize: 12.5,
                ),
              ),
            ],
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dCtx),
            child: const Text('Close'),
          ),
        ],
      ),
    );
  }

  Future<void> _confirmDelete(MedicalRecordItem item) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (dCtx) => AlertDialog(
        backgroundColor: CedalionColors.darkSurface,
        title: const Text('Delete Local Document?'),
        content: Text('Remove "${item.fileName}" from your local demo list?'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dCtx, false),
            child: const Text('Cancel'),
          ),
          ElevatedButton(
            style: ElevatedButton.styleFrom(
              backgroundColor: CedalionColors.emergencyRed,
            ),
            onPressed: () => Navigator.pop(dCtx, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (ok == true) {
      await ref.read(medicalRecordsProvider.notifier).deleteRecord(item.id);
    }
  }

  @override
  Widget build(BuildContext context) {
    final records = ref.watch(medicalRecordsProvider);
    final filtered = _filterCategory == null
        ? records
        : records.where((r) => r.category == _filterCategory).toList();

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      appBar: AppBar(
        title: const Text('Medical Records'),
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(18, 8, 18, 32),
        children: [
          // Clear privacy & local-only notice
          Container(
            padding: const EdgeInsets.all(14),
            decoration: BoxDecoration(
              color: CedalionColors.primary.withValues(alpha: 0.45),
              borderRadius: BorderRadius.circular(18),
              border: Border.all(color: CedalionColors.goldBorderSubtle),
            ),
            child: Row(
              children: const [
                Icon(Icons.shield_outlined, color: CedalionColors.goldAccent),
                SizedBox(width: 10),
                Expanded(
                  child: Text(
                    'Frontend Local Demo Mode: Selected files stay on-device and are NOT uploaded to cloud storage yet.',
                    style: TextStyle(
                      color: CedalionColors.cream,
                      fontSize: 12.2,
                    ),
                  ),
                ),
              ],
            ),
          ),

          const SizedBox(height: 14),

          // Upload / Selection Controls
          CedalionCreamCard(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Add Document Locally',
                  style: CedalionTypography.serifTitle(
                    fontSize: 18,
                    color: CedalionColors.textOnLight,
                  ),
                ),
                const SizedBox(height: 10),
                Row(
                  children: [
                    Expanded(
                      child: ElevatedButton.icon(
                        onPressed: _pickPdf,
                        icon: const Icon(Icons.picture_as_pdf_outlined,
                            size: 18),
                        label: const Text('PDF'),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: ElevatedButton.icon(
                        onPressed: _pickGalleryImage,
                        icon: const Icon(Icons.photo_library_outlined,
                            size: 18),
                        label: const Text('Image'),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: ElevatedButton.icon(
                        onPressed: _captureCamera,
                        icon:
                            const Icon(Icons.camera_alt_outlined, size: 18),
                        label: const Text('Camera'),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                Row(
                  children: [
                    TextButton.icon(
                      onPressed: _stageDemoSample,
                      icon: const Icon(Icons.science_outlined,
                          size: 16, color: CedalionColors.primary),
                      label: const Text(
                        'Stage Sample File',
                        style: TextStyle(color: CedalionColors.primary),
                      ),
                    ),
                    const Spacer(),
                    InkWell(
                      onTap: () => setState(
                          () => _simulateErrorNext = !_simulateErrorNext),
                      child: Row(
                        children: [
                          Checkbox(
                            value: _simulateErrorNext,
                            onChanged: (v) => setState(
                                () => _simulateErrorNext = v ?? false),
                          ),
                          Text(
                            'Test Retry State',
                            style: CedalionTypography.bodySans(
                              fontSize: 11.5,
                              color: CedalionColors.textOnLightMuted,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),

          const SizedBox(height: 14),

          // Category Filters
          SizedBox(
            height: 36,
            child: ListView(
              scrollDirection: Axis.horizontal,
              children: [
                Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: FilterChip(
                    label: const Text('All'),
                    selected: _filterCategory == null,
                    onSelected: (_) => setState(() => _filterCategory = null),
                  ),
                ),
                for (final cat in DocumentCategory.values)
                  Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: FilterChip(
                      label: Text(cat.label),
                      selected: _filterCategory == cat,
                      onSelected: (_) => setState(() => _filterCategory = cat),
                    ),
                  ),
              ],
            ),
          ),

          const SizedBox(height: 14),

          for (final item in filtered)
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: InkWell(
                borderRadius: BorderRadius.circular(20),
                onTap: () => _openPreview(item),
                child: CedalionCreamCard(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Container(
                            width: 44,
                            height: 44,
                            decoration: BoxDecoration(
                              color: CedalionColors.cream,
                              borderRadius: BorderRadius.circular(12),
                            ),
                            child: Icon(
                              item.isImage
                                  ? Icons.image_outlined
                                  : Icons.description_outlined,
                              color: CedalionColors.primary,
                            ),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  item.fileName,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: CedalionTypography.bodySans(
                                    fontSize: 14.5,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                                Text(
                                  '${item.category.label} • ${item.formattedSize} • ${item.dateLabel}',
                                  style: CedalionTypography.bodySans(
                                    fontSize: 12,
                                    color: CedalionColors.textOnLightMuted,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          IconButton(
                            tooltip: 'Delete document',
                            icon: const Icon(
                              Icons.delete_outline_rounded,
                              color: CedalionColors.emergencyRed,
                            ),
                            onPressed: () => _confirmDelete(item),
                          ),
                        ],
                      ),
                      const SizedBox(height: 8),
                      if (item.uploadStage == UploadStage.validating ||
                          item.uploadStage == UploadStage.stagingLocally)
                        Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            LinearProgressIndicator(
                              value: item.uploadProgress,
                              color: CedalionColors.primary,
                              backgroundColor: CedalionColors.warmBeigePill,
                            ),
                            const SizedBox(height: 4),
                            Text(
                              'Staging locally (${(item.uploadProgress * 100).round()}%)...',
                              style: CedalionTypography.bodySans(fontSize: 11.5),
                            ),
                          ],
                        )
                      else if (item.uploadStage == UploadStage.error)
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                item.errorMessage ?? 'Staging error',
                                style: CedalionTypography.bodySans(
                                  fontSize: 12,
                                  color: CedalionColors.emergencyRed,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ),
                            ElevatedButton.icon(
                              onPressed: () => ref
                                  .read(medicalRecordsProvider.notifier)
                                  .retryDocument(item.id),
                              icon: const Icon(Icons.refresh, size: 16),
                              label: const Text('Retry'),
                            ),
                          ],
                        )
                      else
                        Row(
                          children: [
                            const CedalionStatusPill(
                              label: 'Local Demo File (Not Cloud Synced)',
                              backgroundColor: Color(0xFFDDE6DF),
                              foregroundColor: CedalionColors.primary,
                            ),
                            const Spacer(),
                            Text(
                              'Tap to preview',
                              style: CedalionTypography.bodySans(
                                fontSize: 11.5,
                                color: CedalionColors.primary,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ],
                        ),
                    ],
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}
