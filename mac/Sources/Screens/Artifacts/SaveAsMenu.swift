// The button in an artifact's head that saves a copy of it as a file, and
// the menu of the kinds of file.

import AppKit
import Core
import Design
import SwiftUI
import UniformTypeIdentifiers
import Words

/// The button that saves a copy of an artifact as a file. It isn't there for
/// an artifact that can't be made into one.
struct SaveAsMenu: View {
    let files: [ArtifactFileKind]
    @State private var open = false
    @State private var couldNotMake = false
    /// The kind being made. One is made at a time.
    @State private var making = false
    @State private var made: FileToSave?
    /// What the save panel says over the file made.
    @State private var note: AppWords?

    var body: some View {
        if !files.isEmpty {
            IconButton(.save, ArtifactWords.saveAs, tip: ArtifactWords.saveAsTip) {
                couldNotMake = false
                open.toggle()
            }
            .overlay(alignment: .topTrailing) {
                if open { menu.fixedSize().offset(y: 40) }
            }
            .fileExporter(
                isPresented: Binding(get: { made != nil }, set: { if !$0 { made = nil } }),
                document: made.map(MadeFile.init), contentType: kind, defaultFilename: made?.name
            ) { ended in
                if case .failure(let error) = ended { NSAlert(error: error).runModal() }
            }
            .fileDialogMessage(note.map { Text(verbatim: $0.text) })
        }
    }

    private var menu: some View {
        PageMenu(close: { open = false }) {
            MenuHeading(ArtifactWords.saveAs)
            ForEach(files.indices, id: \.self) { index in
                MenuEntry(files[index].title) { Task { await save(files[index]) } }
            }
            if couldNotMake {
                Phrase(ArtifactWords.couldNotMakeFile, .note)
                    .padding(.horizontal, Space.blocks)
                    .padding(.bottom, Space.related)
            }
        }
    }

    private var kind: UTType {
        let ending = (made?.name as NSString?)?.pathExtension ?? ""
        return UTType(filenameExtension: ending) ?? .data
    }

    private func save(_ kind: ArtifactFileKind) async {
        guard !making else { return }
        making = true
        defer { making = false }
        couldNotMake = false
        guard let file = await kind.make() else {
            couldNotMake = true
            return
        }
        open = false
        note = kind.note
        made = file
    }
}

/// The file as the Mac's own save panel writes it, where the owner says.
private struct MadeFile: FileDocument {
    static let readableContentTypes: [UTType] = [.data]
    let data: Data

    init(_ file: FileToSave) {
        data = file.data
    }

    init(configuration: ReadConfiguration) throws {
        data = configuration.file.regularFileContents ?? Data()
    }

    func fileWrapper(configuration: WriteConfiguration) throws -> FileWrapper {
        FileWrapper(regularFileWithContents: data)
    }
}
