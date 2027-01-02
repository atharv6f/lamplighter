// Who signed a copy of the app, asked of macOS.

import Foundation
import Security

/// Whether the copy is whole and has the signer of the app `ours`, which is what
/// that app asks of anything that claims to be it.
func hasSigner(of ours: URL, _ copy: URL) async -> Bool {
    // macOS checks the files side by side and waits for them all. Waiting on one
    // of Swift's own few threads, it could wait for work that gets no thread.
    await withCheckedContinuation { answer in
        DispatchQueue.global().async { answer.resume(returning: checkSigner(ours, copy)) }
    }
}

private func checkSigner(_ ours: URL, _ copy: URL) -> Bool {
    var app: SecStaticCode?
    var asked: SecRequirement?
    var other: SecStaticCode?
    guard SecStaticCodeCreateWithPath(ours as CFURL, [], &app) == errSecSuccess, let app,
        SecCodeCopyDesignatedRequirement(app, [], &asked) == errSecSuccess, let asked,
        SecStaticCodeCreateWithPath(copy as CFURL, [], &other) == errSecSuccess, let other
    else { return false }
    let whole = SecCSFlags(
        rawValue: kSecCSStrictValidate | kSecCSCheckAllArchitectures | kSecCSCheckNestedCode)
    return SecStaticCodeCheckValidity(other, whole, asked) == errSecSuccess
}
