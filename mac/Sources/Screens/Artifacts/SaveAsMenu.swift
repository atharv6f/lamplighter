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
    /// The kinds of file, and what stands over each group of them.
    struct Group {
        let heading: RecordText
        let files: [ArtifactFileKind]
    }

    let groups: [Group]
    @State private var open = false
    @State private var couldNotMake = false
    /// The kind being made. One is made at a time.
    @State private var making = false
    @State private var made: FileToSave?
    /// What the save panel says over the file made.
    @State private var note: AppWords?

    var body: some View {
        if groups.contains(where: { !$0.files.isEmpty }) {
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
            ForEach(groups.indices, id: \.self) { at in
                RecordHeading(groups[at].heading)
                ForEach(groups[at].files.indices, id: \.self) { index in
                    let kind = groups[at].files[index]
                    MenuEntry(kind.title) { Task { await save(kind) } }
                }
            }
            if couldNotMake {
                Phrase(ArtifactWords.couldNotMakeFile, .note)
                    .padding(.horizontal, Space.blocks)
                    .padding(.bottom, Space.related)
            }
        }
    }

    private var kind: UTType {
        if case .files? = made?.holds { return .folder }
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

/// The heading over a group, which may name a tab.
private struct RecordHeading: View {
    let words: RecordText

    init(_ words: RecordText) { self.words = words }

    var body: some View {
        RecordTextView(words, role: .sideHeading)
            .lineLimit(1)
            .padding(.top, Space.related)
            .padding(.horizontal, Space.blocks)
            .padding(.bottom, Space.inControl)
    }
}

/// The file or the folder as the Mac's own save panel writes it, where the
/// owner says.
struct MadeFile: FileDocument {
    static let readableContentTypes: [UTType] = [.data, .folder]
    let holds: FileToSave.Holds

    init(_ file: FileToSave) {
        holds = file.holds
    }

    init(configuration: ReadConfiguration) throws {
        holds = .data(configuration.file.regularFileContents ?? Data())
    }

    func fileWrapper(configuration: WriteConfiguration) throws -> FileWrapper {
        Self.wrapper(of: holds)
    }

    static func wrapper(of holds: FileToSave.Holds) -> FileWrapper {
        switch holds {
        case .data(let data): return FileWrapper(regularFileWithContents: data)
        case .files(let files):
            let folder = FileWrapper(directoryWithFileWrappers: [:])
            for file in files {
                // Two names that are the same to the Mac's disk both stay.
                let wrapper = wrapper(of: file.holds)
                wrapper.preferredFilename = file.name
                folder.addFileWrapper(wrapper)
            }
            return folder
        }
    }
}
