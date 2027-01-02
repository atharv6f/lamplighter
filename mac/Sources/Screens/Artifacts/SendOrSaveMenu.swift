// The button in an artifact's head that saves a copy of it as a file, sends one
// out, or has the chat make another kind of artifact from it.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import UniformTypeIdentifiers
import Words

/// The button and its menu. It isn't there for an artifact with nothing to offer.
struct SendOrSaveMenu: View {
    /// The kinds of file, and what stands over each group of them.
    struct Group {
        let heading: RecordText
        let files: [ArtifactFileKind]
    }

    /// The files of all tabs come before those of the open one.
    let groups: [Group]
    /// The places a copy can be sent to. None where nothing can be sent.
    let offers: [SendOffer]
    /// The apps on this Mac that can open it.
    let apps: [SendOffer]
    /// The apps with a copy whose changes come back, and whose line isn't shown.
    let lookIn: [SendOffer]
    let look: (SendPlace) -> Void
    /// Sends a copy to one of them.
    let send: (SendPlace) -> Void
    /// Asks the chat beside it for another kind. Nil where it can't make one.
    let make: ((ArtifactType) -> Void)?
    @State private var open: Bool
    @State private var couldNotMake = false
    /// The kind being made. One is made at a time.
    @State private var making = false
    @State private var made: FileToSave?
    /// What the save panel says over the file made.
    @State private var note: AppWords?
    @State private var anchor = ShareAnchor()

    /// `opened` is for a picture that shows the menu.
    init(
        groups: [Group], offers: [SendOffer], opened: Bool, apps: [SendOffer],
        lookIn: [SendOffer], look: @escaping (SendPlace) -> Void,
        send: @escaping (SendPlace) -> Void, make: ((ArtifactType) -> Void)?
    ) {
        self.groups = groups
        self.offers = offers
        self.apps = apps
        self.lookIn = lookIn
        self.look = look
        self.send = send
        self.make = make
        _open = State(initialValue: opened)
    }

    var body: some View {
        if groups.contains(where: { !$0.files.isEmpty }) {
            Button {
                couldNotMake = false
                open.toggle()
            } label: {
                Text(verbatim: SendOutWords.sendOrSave.text)
            }
            .buttonStyle(.canvas(.line, height: .small))
            .background { ShareAnchorView(anchor: anchor) }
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
            MenuHeading(SendOutWords.sendTo)
            ForEach(offers) { offer in
                MenuEntry(offer.title) {
                    open = false
                    send(offer.place)
                }
            }
            MenuEntry(SendOutWords.share) { Task { await share() } }
            if !apps.isEmpty {
                MenuHeading(SendOutWords.openIn)
                ForEach(apps) { app in
                    MenuEntry(app.title) {
                        open = false
                        send(app.place)
                    }
                }
            }
            if !lookIn.isEmpty {
                MenuHeading(SendOutWords.lookIn)
                ForEach(lookIn) { app in
                    MenuEntry(app.title) {
                        open = false
                        look(app.place)
                    }
                }
            }
            if let make {
                MenuHeading(SendOutWords.makeFrom)
                ForEach([ArtifactType.slides, .whiteboard], id: \.self) { type in
                    if let name = ArtifactWords.type(type) {
                        MenuEntry(name) {
                            open = false
                            make(type)
                        }
                    }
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
        guard let file = await file(kind) else { return }
        open = false
        note = kind.note
        made = file
    }

    /// Opens the Mac's share menu, with the file that reads the same everywhere.
    /// What is picked there gets it, and the owner sends it from there.
    private func share() async {
        let files = groups.last?.files ?? []
        guard let kind = files.first(where: { $0.title == MadePageWords.pdf }) ?? files.first,
            let file = await file(kind)
        else { return }
        guard let url = SharedFiles.put(file) else {
            couldNotMake = true
            return
        }
        open = false
        anchor.share(url)
    }

    private func file(_ kind: ArtifactFileKind) async -> FileToSave? {
        guard !making else { return nil }
        making = true
        defer { making = false }
        couldNotMake = false
        let file = await kind.make()
        couldNotMake = file == nil
        return file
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
