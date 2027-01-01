// The files that hold every tab of an artifact: one PDF, and a file for each
// kind of tab, together in a folder. No Word or Excel file can hold them all.

import Foundation
import LinkRecords
import Words

/// The files that hold every tab of an artifact.
public enum TabFiles {
    /// They are in this order in the menu's words and in the folder.
    private static let types: [ArtifactType] = [
        .document, .sheet, .slides, .page, .whiteboard,
    ]

    /// The kinds of file, or none for an artifact with one tab or without any. `pdf` makes one
    /// PDF of these tabs, each beginning on a page of its own.
    @MainActor public static func kinds(
        _ tabs: ArtifactTabs, loader: ReadLoader,
        pdf: @escaping @MainActor ([ShownArtifact]) async -> Data?
    ) -> [ArtifactFileKind] {
        guard case .shown(let shown) = tabs.open.state, shown.namedTab != nil else {
            return []
        }
        let title = FileToSave.plain(shown.artifact.title)
        let whole = ArtifactFileKind("PDF") {
            guard let all = await tabs.all(), let data = await pdf(all) else { return nil }
            return FileToSave(name: "\(title).pdf", data: data)
        }
        let held = types.filter { type in shown.tabs.contains { $0.type == type } }
        if held.count == 1 {
            // They share a file, and it can be opened as it is.
            return [whole]
                + ServiceFile.of(held[0]).map {
                    ArtifactFileKind($0, of: shown, tab: nil, loader: loader)
                }
        }
        let names = held.map { ServiceFile.of($0).first?.title ?? "PDF" }
        let folder = ArtifactFileKind(TabWords.files(names)) {
            var files: [FileToSave] = []
            for type in held {
                guard
                    let file = await file(of: type, in: tabs, shown, loader: loader, pdf: pdf)
                else { return nil }
                files.append(file.named(name(of: type, among: shown.tabs)))
            }
            return FileToSave(folder: title, of: files)
        }
        return [whole, folder]
    }

    /// The one file of all tabs of a type.
    @MainActor private static func file(
        of type: ArtifactType, in tabs: ArtifactTabs, _ shown: ShownArtifact, loader: ReadLoader,
        pdf: @MainActor ([ShownArtifact]) async -> Data?
    ) async -> FileToSave? {
        if let file = ServiceFile.of(type).first {
            return await ArtifactFileKind(file, of: shown, tab: nil, loader: loader).make()
        }
        guard let all = await tabs.all(), let data = await pdf(all.filter { $0.type == type })
        else { return nil }
        return FileToSave(name: "\(type.rawValue).pdf", data: data)
    }

    /// The tab's name, or what they all are when several share the file.
    private static func name(of type: ArtifactType, among tabs: [ArtifactTab]) -> String {
        let held = tabs.filter { $0.type == type }
        return held.count == 1 ? held[0].name : TabWords.several(type).text
    }
}
