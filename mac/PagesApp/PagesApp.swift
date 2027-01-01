// The small app that asks Pages for an open document as a Word file. macOS asks
// the owner whether one app may ask another, by that app's name, and only for an
// app that says it wants to. Lamplighter's own app may do no such thing, so it
// opens this one for each request. It shows no window and changes no document.

import AppKit
import Carbon

/// What is asked: the document's name, and the file to make.
private struct Request: Decodable {
    let name: String
    let to: String
}

/// It is opened with two paths: the file with the request, and the one for its answer.
@main
struct PagesApp {
    @MainActor static func main() {
        let paths = Array(CommandLine.arguments.dropFirst())
        guard paths.count == 2, let given = FileManager.default.contents(atPath: paths[0]),
            let request = try? JSONDecoder().decode(Request.self, from: given)
        else { exit(1) }
        try? Data(answer(request).utf8).write(
            to: URL(fileURLWithPath: paths[1]), options: .withoutOverwriting)
    }

    @MainActor private static func answer(_ request: Request) -> String {
        // The script would start Pages, and a document isn't open in it then.
        let running = NSRunningApplication.runningApplications(
            withBundleIdentifier: "com.apple.iWork.Pages")
        guard !running.isEmpty else { return "not open" }
        var problem: NSDictionary?
        guard let script = NSAppleScript(source: source) else { return "failed" }
        let said = script.executeAppleEvent(call(request), error: &problem)
        if let number = problem?[NSAppleScript.errorNumber] as? Int {
            // What macOS says when the owner did not let it.
            return number == -1743 ? "not allowed" : "failed"
        }
        return said.stringValue ?? "failed"
    }

    /// The call of the script's one handler. The name and the path go in as values,
    /// so nothing in them is ever read as a script.
    private static func call(_ request: Request) -> NSAppleEventDescriptor {
        let given = NSAppleEventDescriptor.list()
        given.insert(NSAppleEventDescriptor(string: request.name), at: 1)
        given.insert(NSAppleEventDescriptor(string: request.to), at: 2)
        let event = NSAppleEventDescriptor(
            eventClass: AEEventClass(kASAppleScriptSuite), eventID: AEEventID(kASSubroutineEvent),
            targetDescriptor: nil, returnID: AEReturnID(kAutoGenerateReturnID),
            transactionID: AETransactionID(kAnyTransactionID))
        // A handler's name is looked for in small letters.
        event.setDescriptor(
            NSAppleEventDescriptor(string: "wordfile"), forKeyword: AEKeyword(keyASSubroutineName))
        event.setDescriptor(given, forKeyword: AEKeyword(keyDirectObject))
        return event
    }

    private static let source = """
        on wordfile(wanted, target)
            set found to {}
            with timeout of 60 seconds
                tell application id "com.apple.iWork.Pages"
                    repeat with each in documents
                        set called to name of each
                        if called is in {wanted, wanted & ".docx", wanted & ".pages"} then
                            set end of found to contents of each
                        end if
                    end repeat
                    if (count of found) is 0 then return "not open"
                    if (count of found) > 1 then return "several"
                    export (item 1 of found) to (POSIX file target) as Microsoft Word
                end tell
            end timeout
            return "made"
        end wordfile
        """
}
