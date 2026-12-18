import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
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
  bool _uploading = false;
  String? _uploadError;
  ({String fileName, Uint8List bytes, DocumentCategory category})? _lastFailed;

  Future<void> _pickPdf() async {
    try {
      final result = await FilePicker.platform.pickFiles(
        type: FileType.custom,
        allowedExtensions: ['pdf'],
        withData: true,
      );
      if (result == null || result.files.isEmpty) return;
      final file = result.files.first;
      final bytes = file.bytes;
      if (bytes == null) {
        _showError('Unable to read PDF bytes on this device.');
        return;
      }
      if (!mounted) return;
      await _confirmAndUpload(fileName: file.name, bytes: bytes);
    } catch (e) {
      if (mounted) _showError('PDF picker error: $e');
    }
  }

  Future<void> _pickImage(ImageSource source) async {
    try {
      final xFile = await _imagePicker.pickImage(source: source);
      if (xFile == null) return;
      final bytes = await xFile.readAsBytes();
      if (!mounted) return;
      await _confirmAndUpload(fileName: xFile.name, bytes: bytes);
    } catch (e) {
      if (mounted) _showError('Image selection error: $e');
    }
  }

  Future<void> _confirmAndUpload({
    required String fileName,
    required Uint8List bytes,
  }) async {
    DocumentCategory chosenCategory = DocumentCategory.labReport;

    final confirmed = await showCedalionBottomSheet<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheetState) {
          final kb = (bytes.length / 1024).toStringAsFixed(1);
          return Padding(
            padding: const EdgeInsets.fromLTRB(20, 14, 20, 26),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Upload to Private Clinical Vault',
                  style: CedalionTypography.serifTitle(
                    fontSize: 20,
                    color: CedalionColors.cream,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  '$fileName ($kb KB)\nStored in a private Supabase Storage bucket with RLS consent protection.',
                  style: const TextStyle(
                    color: CedalionColors.textOnDarkMuted,
                    fontSize: 12.5,
                  ),
                ),
                const SizedBox(height: 12),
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
                    icon: const Icon(Icons.cloud_upload_outlined),
                    label: const Text('Confirm Encrypted Upload'),
                  ),
                ),
              ],
            ),
          );
        },
      ),
    );

    if (confirmed == true && mounted) {
      await _performUpload(
        fileName: fileName,
        bytes: bytes,
        category: chosenCategory,
      );
    }
  }

  Future<void> _performUpload({
    required String fileName,
    required Uint8List bytes,
    required DocumentCategory category,
  }) async {
    setState(() {
      _uploading = true;
      _uploadError = null;
    });
    final res = await ref.read(medicalRecordsProvider.notifier).uploadDocument(
          fileName: fileName,
          bytes: bytes,
          category: category,
        );
    if (!mounted) return;
    setState(() {
      _uploading = false;
      if (res != null && res.stage == UploadStage.error) {
        _uploadError = res.error;
        _lastFailed = (fileName: fileName, bytes: bytes, category: category);
      } else {
        _lastFailed = null;
      }
    });
  }

  void _showError(String msg) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        backgroundColor: CedalionColors.emergencyRed,
        content: Text(msg),
      ),
    );
  }

  Future<void> _openSignedPreview(MedicalRecordItem item) async {
    try {
      final signedUrl =
          await ref.read(medicalRecordsProvider.notifier).getSignedUrl(item);
      if (!mounted) return;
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
              const CedalionStatusPill(
                label: 'Authorized Short-Lived Signed URL (120s)',
                icon: Icons.lock_outline_rounded,
              ),
              const SizedBox(height: 12),
              if (item.isImage)
                ClipRRect(
                  borderRadius: BorderRadius.circular(12),
                  child: Image.network(
                    signedUrl,
                    height: 210,
                    width: double.infinity,
                    fit: BoxFit.cover,
                    errorBuilder: (_, _, _) => const Text(
                      'Could not load image preview.',
                      style: TextStyle(color: CedalionColors.textOnDarkMuted),
                    ),
                  ),
                )
              else
                Text(
                  '${item.category.label} • ${item.formattedSize}\nBucket: ${item.doctorName}',
                  style: const TextStyle(color: CedalionColors.cream),
                ),
              const SizedBox(height: 10),
              SelectableText(
                signedUrl,
                maxLines: 2,
                style: const TextStyle(
                  color: CedalionColors.goldAccent,
                  fontSize: 11,
                ),
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () {
                Clipboard.setData(ClipboardData(text: signedUrl));
                Navigator.pop(dCtx);
                ScaffoldMessenger.of(context).showSnackBar(
                  const SnackBar(
                    content: Text('Signed URL copied (expires in 120s).'),
                  ),
                );
              },
              child: const Text('Copy Signed URL'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(dCtx),
              child: const Text('Close'),
            ),
          ],
        ),
      );
    } catch (e) {
      if (mounted) _showError('Unable to generate signed URL: $e');
    }
  }

  Future<void> _confirmDelete(MedicalRecordItem item) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (dCtx) => AlertDialog(
        backgroundColor: CedalionColors.darkSurface,
        title: const Text('Delete Document?'),
        content: Text('Permanently delete "${item.fileName}" from storage?'),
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
      await ref.read(medicalRecordsProvider.notifier).deleteRecord(item);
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
      appBar: AppBar(title: const Text('Medical Records')),
      body: RefreshIndicator(
        onRefresh: () => ref.read(medicalRecordsProvider.notifier).refresh(),
        child: ListView(
          padding: const EdgeInsets.fromLTRB(18, 8, 18, 32),
          children: [
            CedalionCreamCard(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Private Supabase Storage Upload',
                    style: CedalionTypography.serifTitle(
                      fontSize: 18,
                      color: CedalionColors.textOnLight,
                    ),
                  ),
                  const SizedBox(height: 8),
                  Row(
                    children: [
                      Expanded(
                        child: ElevatedButton.icon(
                          onPressed: _uploading ? null : _pickPdf,
                          icon: const Icon(Icons.picture_as_pdf_outlined,
                              size: 18),
                          label: const Text('PDF'),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: ElevatedButton.icon(
                          onPressed: _uploading
                              ? null
                              : () => _pickImage(ImageSource.gallery),
                          icon: const Icon(Icons.photo_library_outlined,
                              size: 18),
                          label: const Text('Image'),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: ElevatedButton.icon(
                          onPressed: _uploading
                              ? null
                              : () => _pickImage(ImageSource.camera),
                          icon: const Icon(Icons.camera_alt_outlined, size: 18),
                          label: const Text('Camera'),
                        ),
                      ),
                    ],
                  ),
                  if (_uploading) ...[
                    const SizedBox(height: 12),
                    const LinearProgressIndicator(color: CedalionColors.primary),
                  ],
                  if (_uploadError != null) ...[
                    const SizedBox(height: 10),
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            _uploadError!,
                            style: const TextStyle(
                              color: CedalionColors.emergencyRed,
                              fontSize: 12,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ),
                        if (_lastFailed != null)
                          TextButton(
                            onPressed: () => _performUpload(
                              fileName: _lastFailed!.fileName,
                              bytes: _lastFailed!.bytes,
                              category: _lastFailed!.category,
                            ),
                            child: const Text('Retry'),
                          ),
                      ],
                    ),
                  ],
                ],
              ),
            ),
            const SizedBox(height: 12),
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
                      onSelected: (_) =>
                          setState(() => _filterCategory = null),
                    ),
                  ),
                  for (final cat in DocumentCategory.values)
                    Padding(
                      padding: const EdgeInsets.only(right: 8),
                      child: FilterChip(
                        label: Text(cat.label),
                        selected: _filterCategory == cat,
                        onSelected: (_) =>
                            setState(() => _filterCategory = cat),
                      ),
                    ),
                ],
              ),
            ),
            const SizedBox(height: 14),
            if (filtered.isEmpty)
              const Padding(
                padding: EdgeInsets.all(24),
                child: Text(
                  'No medical documents uploaded yet.',
                  textAlign: TextAlign.center,
                  style: TextStyle(color: CedalionColors.textOnDarkMuted),
                ),
              )
            else
              for (final item in filtered)
                Padding(
                  padding: const EdgeInsets.only(bottom: 12),
                  child: InkWell(
                    borderRadius: BorderRadius.circular(20),
                    onTap: () => _openSignedPreview(item),
                    child: CedalionCreamCard(
                      padding: const EdgeInsets.all(14),
                      child: Row(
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
                            icon: const Icon(
                              Icons.delete_outline_rounded,
                              color: CedalionColors.emergencyRed,
                            ),
                            onPressed: () => _confirmDelete(item),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
          ],
        ),
      ),
    );
  }
}
