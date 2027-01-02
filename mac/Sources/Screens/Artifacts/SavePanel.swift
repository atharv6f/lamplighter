// Saves a file or a folder made from an artifact where the owner says, in the
// Mac's own save panel. SwiftUI's exporter calls every kind of ours "Data"
// there, so the panel is asked for directly.

import AppKit
import Core
import UniformTypeIdentifiers
import Words

/// Opens the panel, and writes the file once the owner picked a place. `note`
/// is what the panel says over it.
@MainActor func saveWhereTheOwnerSays(_ file: FileToSave, note: AppWords?) {
    let panel = savePanel(for: file, note: note)
    panel.begin { response in
        guard response == .OK, let url = panel.url else { return }
        do {
            try write(file.holds, to: url) {
                try FileManager.default.trashItem(at: $0, resultingItemURL: nil)
            }
        } catch {
            NSAlert(error: error).runModal()
        }
    }
}

/// Writes the file or the folder at the place the owner said. `toTrash` moves
/// what is at a place to the Trash.
func write(_ holds: FileToSave.Holds, to url: URL, toTrash: (URL) throws -> Void) throws {
    // "Replace" on a folder takes out all that is in it, files of the owner's
    // own too. So they can be had back, and nothing is written if they can't.
    if case .files = holds, FileManager.default.fileExists(atPath: url.path) {
        try toTrash(url)
    }
    // All of it or nothing: a file that stood there stays when the write fails.
    try fileWrapper(of: holds).write(to: url, options: .atomic, originalContentsURL: nil)
}

/// The panel with the file's name and kind in it.
@MainActor func savePanel(for file: FileToSave, note: AppWords?) -> NSSavePanel {
    let panel = NSSavePanel()
    panel.nameFieldStringValue = file.name
    panel.message = note?.text ?? ""
    // A folder has no kind to keep to, nor has an ending macOS doesn't know.
    if case .data = file.holds {
        let ending = (file.name as NSString).pathExtension
        panel.allowedContentTypes = UTType(filenameExtension: ending).map { [$0] } ?? []
    }
    return panel
}

/// The file or the folder as the Mac writes it.
func fileWrapper(of holds: FileToSave.Holds) -> FileWrapper {
    switch holds {
    case .data(let data): return FileWrapper(regularFileWithContents: data)
    case .files(let files):
        let folder = FileWrapper(directoryWithFileWrappers: [:])
        for file in files {
            // Two names that are the same to the Mac's disk both stay.
            let wrapper = fileWrapper(of: file.holds)
            wrapper.preferredFilename = file.name
            folder.addFileWrapper(wrapper)
        }
        return folder
    }
}
