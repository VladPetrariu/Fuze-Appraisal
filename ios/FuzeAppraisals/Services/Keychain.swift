import Foundation
import Security

/// The backend's session token (#12), kept in the Keychain as one generic password: service
/// `ca.bchacks.fuzeappraisals`, account `session`. It's readable after the first unlock and stays
/// on this iPhone: it isn't copied to a new phone.
enum Keychain {
    struct SaveError: Error {
        let status: OSStatus
    }

    private static let service = "ca.bchacks.fuzeappraisals"
    private static let account = "session"

    private static var item: [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
    }

    /// Stores the token, replacing any token already there.
    static func save(_ token: String) throws {
        delete()
        var attributes = item
        attributes[kSecValueData as String] = Data(token.utf8)
        attributes[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        let status = SecItemAdd(attributes as CFDictionary, nil)
        guard status == errSecSuccess else { throw SaveError(status: status) }
    }

    /// The stored token, or nil when there's none.
    static func load() -> String? {
        var query = item
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &result) == errSecSuccess,
              let data = result as? Data,
              let token = String(data: data, encoding: .utf8),
              !token.isEmpty else { return nil }
        return token
    }

    /// Removes the token. Nothing happens when there's none.
    static func delete() {
        SecItemDelete(item as CFDictionary)
    }
}
