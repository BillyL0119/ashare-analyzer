import Foundation

// MARK: - Error types

enum APIError: Error, LocalizedError {
    case networkError(Error)
    case httpError(Int, String)
    case decodingError(Error)
    case timeout

    var errorDescription: String? { APIError.text(for: self) }

    /// One sentence for a failed request, in the language the app is set to. The system's own description comes
    /// in the phone's language ("The Internet connection appears to be offline." inside a Chinese screen) and
    /// used to be shown as is. A refusal (HTTP 4xx) keeps the server's reason, which says what to change.
    static func text(for error: Error) -> String {
        if let api = error as? APIError {
            switch api {
            case .timeout:
                return L("error.timeout")
            case .networkError(let inner):
                return inner is APIError ? L("连接不上服务器，请稍后再试") : text(for: inner)
            case .decodingError:
                return L("error.decoding")
            case .httpError(let code, let msg):
                let reason = msg.trimmingCharacters(in: .whitespacesAndNewlines)
                if code == 429 { return L("请求太频繁，请稍后再试") }
                // A web-server error page (HTML), a raw JSON body or the framework's bare "Not Found" is nothing
                // a reader can act on
                let readable = !reason.isEmpty && reason.count <= 200 && reason != "Not Found"
                    && !["<", "{", "["].contains { reason.hasPrefix($0) }
                if (400..<500).contains(code) { return readable ? reason : L("出错了，请稍后再试") }
                return L("服务器暂时出错，请稍后再试")
            }
        }
        if let url = error as? URLError {
            switch url.code {
            case .timedOut:
                return L("error.timeout")
            case .notConnectedToInternet, .networkConnectionLost, .dataNotAllowed, .internationalRoamingOff:
                return L("没有网络连接，请检查网络后重试")
            default:
                return L("连接不上服务器，请稍后再试")
            }
        }
        return L("出错了，请稍后再试")
    }
}

#if DEBUG
/// Debug builds started with `-simulateOffline 1` fail every request the way a phone without a connection does,
/// so each screen's error state can be looked at in the simulator and by the screenshot job.
final class OfflineProtocol: URLProtocol {
    static var isOn: Bool { UserDefaults.standard.bool(forKey: "simulateOffline") }
    override class func canInit(with request: URLRequest) -> Bool { isOn }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() { client?.urlProtocol(self, didFailWithError: URLError(.notConnectedToInternet)) }
    override func stopLoading() {}
}
#endif

// MARK: - APIClient

final class APIClient: @unchecked Sendable {
    static let shared = APIClient()

    private let baseURL = "https://bestfriendstock.com/api"
    private let session: URLSession

    private init() {
        let config = URLSessionConfiguration.default
        config.timeoutIntervalForRequest = 15
        config.timeoutIntervalForResource = 60
        config.tlsMinimumSupportedProtocolVersion = .TLSv12
        #if DEBUG
        config.protocolClasses = [OfflineProtocol.self] + (config.protocolClasses ?? [])
        #endif
        self.session = URLSession(configuration: config)
    }

    // MARK: GET

    func get<T: Decodable>(_ path: String, params: [String: String] = [:], persist: Bool = false) async throws -> T {
        let url = try buildURL(path: path, params: params)
        let request = URLRequest(url: url)
        return try await perform(request, persistKey: persist ? url : nil)
    }

    /// Last successful response for this request, if it is younger than 24 hours.
    func cached<T: Decodable>(_ path: String, params: [String: String] = [:]) -> T? {
        guard let url = try? buildURL(path: path, params: params),
              let data = ResponseCache.load(for: url) else { return nil }
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try? decoder.decode(T.self, from: data)
    }

    // MARK: Raw GET (keys left as sent)

    /// The body of a GET as bytes, for payloads whose dictionary keys must stay as sent: string tables keyed by
    /// ids such as "pe_ttm", which the shared decoder's snake_case conversion would rename.
    func getData(_ path: String, params: [String: String] = [:], persist: Bool = false) async throws -> Data {
        let url = try buildURL(path: path, params: params)
        let data = try await performRaw(URLRequest(url: url))
        if persist { ResponseCache.store(data, for: url) }
        return data
    }

    /// Last successful raw response for this request, if it is younger than 24 hours.
    func cachedData(_ path: String, params: [String: String] = [:]) -> Data? {
        guard let url = try? buildURL(path: path, params: params) else { return nil }
        return ResponseCache.load(for: url)
    }

    // MARK: POST

    func post<B: Encodable, T: Decodable>(_ path: String, body: B) async throws -> T {
        let url = try buildURL(path: path)
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(body)
        return try await perform(request)
    }

    // MARK: SSE request builder (used by AI Teacher)

    func sseRequest(path: String, jsonBody: Data) -> URLRequest {
        var request = URLRequest(url: URL(string: baseURL + path)!)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue("text/event-stream", forHTTPHeaderField: "Accept")
        request.httpBody = jsonBody
        request.timeoutInterval = 60
        return request
    }

    // MARK: Private helpers

    private func buildURL(path: String, params: [String: String] = [:]) throws -> URL {
        guard var components = URLComponents(string: baseURL + path) else {
            throw URLError(.badURL)
        }
        if !params.isEmpty {
            components.queryItems = params.map { URLQueryItem(name: $0.key, value: $0.value) }
        }
        guard let url = components.url,
              url.scheme == "https", url.host == "bestfriendstock.com" else { throw URLError(.badURL) }
        return url
    }

    private func performRaw(_ request: URLRequest) async throws -> Data {
        do {
            let (data, response) = try await session.data(for: request)
            guard let http = response as? HTTPURLResponse else {
                throw APIError.networkError(URLError(.badServerResponse))
            }
            guard (200...299).contains(http.statusCode) else {
                let msg = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["detail"] as? String
                    ?? String(data: data, encoding: .utf8) ?? ""
                throw APIError.httpError(http.statusCode, msg)
            }
            return data
        } catch let e as APIError {
            throw e
        } catch let urlError as URLError where urlError.code == .timedOut {
            throw APIError.timeout
        } catch {
            throw APIError.networkError(error)
        }
    }

    private func perform<T: Decodable>(_ request: URLRequest, persistKey: URL? = nil) async throws -> T {
        do {
            let (data, response) = try await session.data(for: request)
            guard let http = response as? HTTPURLResponse else {
                throw APIError.networkError(URLError(.badServerResponse))
            }
            guard (200...299).contains(http.statusCode) else {
                let msg = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["detail"] as? String
                    ?? String(data: data, encoding: .utf8) ?? ""
                throw APIError.httpError(http.statusCode, msg)
            }
            let decoder = JSONDecoder()
            decoder.keyDecodingStrategy = .convertFromSnakeCase
            do {
                let value = try decoder.decode(T.self, from: data)
                if let key = persistKey { ResponseCache.store(data, for: key) }
                return value
            } catch {
                throw APIError.decodingError(error)
            }
        } catch let e as APIError {
            throw e
        } catch let urlError as URLError where urlError.code == .timedOut {
            throw APIError.timeout
        } catch {
            throw APIError.networkError(error)
        }
    }
}
