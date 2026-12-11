// What `link.hello` told the app about the service it reached.

import LinkRecords

/// The link's facts: the service's role, what it offers, its limits, the
/// owner's facts, the proofs it takes and its code revision.
public struct LinkFacts: Sendable, Equatable {
    /// The hello's answer, as it came.
    public let hello: LinkHelloReturns

    /// Gathers what the hello gave.
    public init(hello: LinkHelloReturns) {
        self.hello = hello
    }

    /// Whether the service offers the capability, so its calls may be sent.
    public func offers(_ capability: String) -> Bool {
        hello.capabilities.contains(capability)
    }
}

extension Store {
    /// Keeps what the hello gave. These facts stay when everything else is
    /// dropped by a start-over, since they belong to the connection.
    public func applyHello(_ hello: LinkHelloReturns) {
        facts = LinkFacts(hello: hello)
    }
}
