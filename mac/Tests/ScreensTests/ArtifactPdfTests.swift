// The files that hold every tab of an artifact: one PDF, and a folder.

import AppKit
import Core
import Foundation
import LinkRecords
import PDFKit
import TestKit
import Testing

@testable import Screens

private let look = ArtifactLook(
    name: "Plain", pageColor: "#ffffff", textColor: "#111111", quietColor: "#777777",
    accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia", headingSize: 22,
    textSize: 12, spacing: .normal, corners: 6)

private let tabs = [
    ArtifactTab(id: PartId(rawValue: "p-0000000000a1"), name: "Plan", type: .document),
    ArtifactTab(id: PartId(rawValue: "p-0000000000a2"), name: "Costs", type: .sheet),
    ArtifactTab(id: PartId(rawValue: "p-0000000000a3"), name: "Screen", type: .page),
]

private func shown(
    _ place: Int, parts: String = "[]", tables: [ShownTable] = []
) throws -> ShownArtifact {
    ShownArtifact(
        artifact: Artifact(
            id: ArtifactId(rawValue: "a-00000000000a"), type: .document, title: "Trip",
            keptHere: false, outside: false, version: 1),
        version: 1, look: look,
        parts: try JSONDecoder().decode([ArtifactPart].self, from: Data(parts.utf8)),
        tables: tables, tabs: tabs, tab: tabs[place].id)
}

@Suite(.serialized) @MainActor struct ArtifactPdfTests {
    @Test(.timeLimit(.minutes(2))) func eachTabBeginsOnAPageOfItsOwnUnderItsName() async throws {
        let words = #"""
            [{"id":"p-000000000001","kind":"paragraph","parent":null,"name":"","settings":{},
            "body":{"runs":[{"text":"Bring a rope."}]}}]
            """#
        let page = #"""
            [{"id":"p-000000000002","kind":"page","parent":null,"name":"","settings":{},
            "body":{"html":"<p>Tap to begin</p>"}}]
            """#
        let costs = #"""
            [{"id":"p-000000000003","name":"Costs","note":"","columns":[
            {"id":"p-00000000000a","name":"What","type":"text","choices":[],"right":false,
            "worked":false}],"numbers":[],"marks":[],
            "rows":[{"id":"p-000000000021","mark":null,"own_mark":false,"cells":[{"text":"Ferry"}]}],
            "rows_left":0,"rows_hidden":0}]
            """#
        let tables = try JSONDecoder().decode([ShownTable].self, from: Data(costs.utf8))
        let loader = ShellWindow.picture(of: try artifactFrame([])).context.source.loader
        let made = await ArtifactPdf.made(
            of: [
                try shown(0, parts: words), try shown(1, tables: tables), try shown(2, parts: page),
            ], loader: loader)
        let data = try #require(made)
        let file = try #require(PDFDocument(data: data))
        #expect(file.pageCount == 3)
        let texts = (0..<3).map { file.page(at: $0)?.string ?? "" }
        #expect(texts[0].contains("Plan") && texts[0].contains("Bring a rope."))
        #expect(texts[1].contains("Ferry"))
        #expect(texts[2].contains("Tap to begin"))
        // A table is wide, so its sheets of paper lie on their side.
        let sizes = (0..<2).compactMap { file.page(at: $0)?.bounds(for: .mediaBox).size }
        #expect(sizes[0].width < sizes[0].height && sizes[1].width > sizes[1].height)
        let names = try #require(file.outlineRoot)
        let entries = (0..<names.numberOfChildren).compactMap { names.child(at: $0) }
        #expect(entries.map(\.label) == ["Plan", "Costs", "Screen"])
        #expect(entries.compactMap { $0.destination?.page.map(file.index(for:)) } == [0, 1, 2])
    }

    @Test func aFolderHoldsEachOfItsFiles() throws {
        let files = ["Plan.docx", "Costs.xlsx"].map {
            FileToSave(name: $0, data: Data($0.utf8))
        }
        let wrapper = fileWrapper(of: .files(files))
        #expect(wrapper.isDirectory)
        let held = try #require(wrapper.fileWrappers)
        #expect(held.keys.sorted() == ["Costs.xlsx", "Plan.docx"])
        #expect(held["Plan.docx"]?.regularFileContents == Data("Plan.docx".utf8))
        let one = fileWrapper(of: .data(Data([1])))
        #expect(one.regularFileContents == Data([1]))
    }

    @Test func aFolderThatIsReplacedGoesToTheTrashWithAllThatIsInIt() throws {
        let disk = FileManager.default
        let place = disk.temporaryDirectory.appending(path: UUID().uuidString)
        defer { try? disk.removeItem(at: place) }
        let folder = place.appending(path: "Studio visit")
        let trash = place.appending(path: "Trash")
        try disk.createDirectory(at: folder, withIntermediateDirectories: true)
        try Data("mine".utf8).write(to: folder.appending(path: "old-note.txt"))
        let files = FileToSave.Holds.files([FileToSave(name: "Plan.docx", data: Data([1]))])

        #expect(throws: CocoaError.self) {
            try write(files, to: folder) { _ in throw CocoaError(.fileWriteNoPermission) }
        }
        #expect(try disk.contentsOfDirectory(atPath: folder.path) == ["old-note.txt"])

        try write(files, to: folder) { try disk.moveItem(at: $0, to: trash) }
        #expect(try disk.contentsOfDirectory(atPath: folder.path) == ["Plan.docx"])
        #expect(try disk.contentsOfDirectory(atPath: trash.path) == ["old-note.txt"])
    }

    @MainActor
    @Test(arguments: [
        ("Costs.xlsx", "org.openxmlformats.spreadsheetml.sheet"), ("Plan.pdf", "com.adobe.pdf"),
        ("Costs.csv", "public.comma-separated-values-text"),
    ])
    func theSavePanelKeepsToTheKindOfTheFile(name: String, kind: String) {
        let panel = savePanel(for: FileToSave(name: name, data: Data()), note: nil)
        #expect(panel.allowedContentTypes.map(\.identifier) == [kind])
    }
}
