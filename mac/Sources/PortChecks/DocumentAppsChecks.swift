// The checks every `DocumentApps` passes: the Mac's and the list alike. None opens
// an app.

import Foundation
import Ports
import Testing

/// Runs every check of `DocumentApps` that needs neither app. `held` gives the
/// bytes of a copy, or nil when it isn't kept.
public func checkDocumentApps(
    _ apps: any DocumentApps, held: (OpenedCopy) async -> Data?
) async {
    let copy = OpenedCopy(id: "k-1", name: "Harvest plan.docx")
    let data = Data("made up".utf8)
    #expect(await apps.open(copy, in: .word) == .notOpened)
    #expect(await apps.put(data, as: copy))
    #expect(await held(copy) == data)
    // What the owner may have changed since is never written over.
    #expect(await !apps.put(Data("another".utf8), as: copy))
    #expect(await held(copy) == data)
    for (id, name) in [
        ("../k-2", "a.docx"), ("", "a.docx"), ("k-2", "../a.docx"), ("k-2", ".."), ("k-2", ""),
    ] {
        #expect(await !apps.put(data, as: OpenedCopy(id: id, name: name)), "\(id) \(name)")
    }
}
