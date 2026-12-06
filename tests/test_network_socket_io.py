#!/usr/bin/env python3
"""Characterize actual WP7 socket methods with scripted Winsock/Crypto/UI boundaries.

This is a bounded host-side orchestration test, not a Winsock, CryptoAPI, thread,
peer-handshake, or file-transfer integration test. Only wire fields declared as
Windows long are mapped to int32_t on non-Windows hosts; no product source changes.
"""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile


def braced_item(text, pattern):
    match = re.search(pattern, text)
    if not match:
        raise ValueError(f"definition not found: {pattern}")
    start = match.end() - 1
    tokens = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[{}]')
    depth = 0
    for token in tokens.finditer(text, start):
        if token.group() == "{":
            depth += 1
        elif token.group() == "}":
            depth -= 1
            if depth == 0:
                return text[match.start():token.end()]
    raise ValueError(f"unclosed definition: {pattern}")


def definition(text, name):
    return braced_item(text, r"(?:static\s+)?(?:int|BOOL|void)\s+" + re.escape(name) + r"\s*\([^;]*?\)\s*\{")


PRELUDE = r'''
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
#if defined(__unix__)
#include <arpa/inet.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>
// Keep native calls before the scripted Winsock-name macros below.
static int HostSelect(int socket, int milliseconds) {
    fd_set set; FD_ZERO(&set); FD_SET(socket, &set);
    timeval timeout{milliseconds / 1000, (milliseconds % 1000) * 1000};
    return ::select(socket + 1, &set, nullptr, nullptr, &timeout);
}
static int HostSend(int socket, const char* data, int size, int flags) {
    return static_cast<int>(::send(socket, data, static_cast<std::size_t>(std::min(size, 2)), flags));
}
static int HostRecv(int socket, char* data, int size, int flags) {
    return static_cast<int>(::recv(socket, data, static_cast<std::size_t>(std::min(size, 2)), flags));
}
#endif
namespace WP7Socket {
using BOOL = int;
using CHAR = char;
using UCHAR = unsigned char;
using INT_PTR = std::ptrdiff_t;
using SOCKET = int;
using LPVOID = void*;
using u_long = std::uint32_t;
constexpr BOOL TRUE = 1, FALSE = 0;
constexpr int SOCKET_ERROR = -1, FIONREAD = 1, MAX_COMPUTERNAME_LENGTH = 15;
#define _T(x) x
#define SEND_INFO_VERSION_1 1
#define SEND_INFO_VERSION_2 2
#define SEND_INFO_SHA256_HEX_LEN 64
#define SEND_INFO_SHA256_BUF_LEN 65
std::vector<std::string> events;
void Record(const std::string& event) { events.push_back(event); }
void Check(bool okay, const std::string& message) {
    if (!okay) {
        std::cerr << "FAIL: " << message << '\n';
        for (const auto& event : events) std::cerr << "  " << event << '\n';
        throw std::runtime_error(message);
    }
}
#define ASSERT(condition) do { if (!(condition)) Record("assert"); } while (false)
struct CString {
    std::string value;
    CString(const char* text = "") : value(text) {}
    CString(std::string text) : value(std::move(text)) {}
    void Empty() { value.clear(); }
    bool operator==(const char* rhs) const { return value == rhs; }
    bool operator!=(const char* rhs) const { return value != rhs; }
};
using CStringA = CString;
std::ostream& operator<<(std::ostream& out, const CString& text) { return out << text.value; }
template<class... Args> CString StrF(const char* format, const Args&... args) {
    std::ostringstream out; out << format; ((out << '|' << args), ...); return CString(out.str());
}
void LogSendRecieveInfo(const CString& text) { Record("log:" + text.value); }
struct PasswordArray {
    std::vector<CString> values;
    INT_PTR GetSize() const { return static_cast<INT_PTR>(values.size()); }
    const CString& operator[](INT_PTR index) const { return values.at(static_cast<std::size_t>(index)); }
};
struct CGetSetOptions {
    static inline CString m_csPassword{"primary"};
    static inline PasswordArray m_csNetworkPasswordArray;
    static inline int timeout = 300;
    static int GetNetworkReadTimeoutMS() { return timeout; }
};
struct CTextConvert { static CString UnicodeToUTF8(const CString& text) { return text; } };
struct App { long m_lLastGoodIndexForNextworkPassword = -2; } theApp;
struct CFileTransferProgressDlg {
    CString text{"before"}; bool cancel = false;
    CString GetMessage() { Record("progress:get"); return text; }
    void SetMessage(const CString& next) { text = next; Record("progress:set:" + text.value); }
    void PumpMessages() { Record("progress:pump"); }
    bool Cancelled() { Record("progress:cancel?"); return cancel; }
};
struct SelectStep { int result; bool ready = true; };
std::deque<SelectStep> selects;
std::deque<int> reads, writes;
std::vector<UCHAR> incoming, sent;
std::size_t inputOffset = 0;
bool hostLoopback = false;
struct StubFdSet { bool ready = false; int fd = -1; };
struct StubTimeval { long tv_sec = 0, tv_usec = 0; };
#ifdef FD_ZERO
#undef FD_ZERO
#undef FD_SET
#undef FD_ISSET
#endif
#define fd_set StubFdSet
#define timeval StubTimeval
#define FD_ZERO(set) do { (set)->ready = false; (set)->fd = -1; } while (false)
#define FD_SET(sock,set) do { (set)->ready = true; (set)->fd = (sock); } while (false)
#define FD_ISSET(sock,set) ((set)->ready && (set)->fd == (sock))
int ScriptSelect(int n, StubFdSet* set, void*, void*, StubTimeval* timeout) {
    Record("select:" + std::to_string(n) + ":" + std::to_string(timeout->tv_sec) + ":" + std::to_string(timeout->tv_usec));
    #if defined(__unix__)
    if (hostLoopback) {
        const int result = HostSelect(set->fd, static_cast<int>(timeout->tv_sec * 1000 + timeout->tv_usec / 1000));
        set->ready = result > 0; return result;
    }
#endif
    Check(!selects.empty(), "unexpected select call");
    const SelectStep step = selects.front(); selects.pop_front(); set->ready = step.ready; return step.result;
}
int ScriptRecv(int socket, char* out, int wanted, int flags) {
    #if defined(__unix__)
    if (hostLoopback) { Record("host-recv:" + std::to_string(wanted)); return HostRecv(socket, out, wanted, flags); }
#endif
    Check(socket == 7 && flags == 0, "receive socket and flags"); Record("recv:" + std::to_string(wanted));
    Check(!reads.empty(), "unexpected receive call"); const int result = reads.front(); reads.pop_front();
    if (result > 0) {
        Check(result <= wanted && inputOffset + result <= incoming.size(), "scripted read bounds");
        std::memcpy(out, incoming.data() + inputOffset, static_cast<std::size_t>(result)); inputOffset += result;
    }
    return result;
}
int ScriptSend(int socket, const char* data, int wanted, int flags) {
    #if defined(__unix__)
    if (hostLoopback) { Record("host-send:" + std::to_string(wanted)); return HostSend(socket, data, wanted, flags); }
#endif
    Check(socket == 7 && flags == 0, "send socket and flags"); Record("send:" + std::to_string(wanted));
    Check(!writes.empty(), "unexpected send call"); const int result = writes.front(); writes.pop_front();
    if (result > 0) { Check(result <= wanted, "scripted write bounds"); sent.insert(sent.end(), data, data + result); }
    return result;
}
#define select ScriptSelect
#define recv ScriptRecv
#define send ScriptSend
int WSAGetLastError() { Record("wsa-error"); return 10054; }
int pendingResult = 0;
u_long pendingBytes = 0;
int ioctlsocket(int socket, int command, u_long* pending) {
    Check(socket == 7 && command == FIONREAD, "pending-byte query arguments");
    Record("pending"); *pending = pendingBytes; return pendingResult;
}
struct DecryptStep { bool okay; std::vector<UCHAR> bytes; };
std::deque<DecryptStep> decryptSteps;
bool encryptionOkay = true, encryptionAlias = false;
std::vector<UCHAR> encryptionBytes{'e','n','c'};
struct CEncryption {
    bool Encrypt(UCHAR* input, long length, const CString& password, UCHAR*& output, int& size) {
        Record("encrypt:" + std::to_string(length) + ":" + password.value);
        if (!encryptionOkay) return false;
        if (encryptionAlias) { output = input; size = static_cast<int>(length); }
        else { size = static_cast<int>(encryptionBytes.size()); output = new UCHAR[size]; std::copy(encryptionBytes.begin(), encryptionBytes.end(), output); }
        return true;
    }
    bool Decrypt(UCHAR*, long length, const CString& password, UCHAR*& output, int& size) {
        Record("decrypt:" + std::to_string(length) + ":" + password.value);
        Check(!decryptSteps.empty(), "unexpected decrypt call"); const DecryptStep step = decryptSteps.front(); decryptSteps.pop_front();
        if (!step.okay) return false;
        size = static_cast<int>(step.bytes.size()); output = new UCHAR[size]; std::copy(step.bytes.begin(), step.bytes.end(), output); return true;
    }
    void FreeBuffer(UCHAR* data) { Record("free"); delete[] data; }
};
@WIRE@
struct CSendSocket {
    CEncryption* m_pEncryptor = nullptr; SOCKET m_Connection = 7;
    BOOL SendExactSize(char* pData, long lLength, bool bEncrypt);
    BOOL SendCSendData(CSendInfo& data, MyEnums::eSendType type);
};
struct CRecieveSocket {
    CEncryption* m_pEncryptor = nullptr; SOCKET m_Sock = 7;
    UCHAR* m_pDataReturnedFromDecrypt = nullptr; CFileTransferProgressDlg* m_pProgress = nullptr;
    BOOL RecieveExactSize(char* pData, long lSize);
    BOOL RecieveCSendInfo(CSendInfo* pInfo);
    BOOL DecryptWithConfiguredPasswords(const char* pInput, long lInSize, long& lOutSize);
    void FreeDecryptedData();
};
'''

TESTS = r'''
void Reset() {
    events.clear(); selects.clear(); reads.clear(); writes.clear(); incoming.clear(); sent.clear(); inputOffset = 0; hostLoopback = false;
    decryptSteps.clear(); encryptionOkay = true; encryptionAlias = false; encryptionBytes = {'e','n','c'};
    CGetSetOptions::m_csPassword = "primary"; CGetSetOptions::m_csNetworkPasswordArray.values.clear();
    CGetSetOptions::timeout = 300; theApp.m_lLastGoodIndexForNextworkPassword = -2;
    pendingBytes = 0; pendingResult = 0;
}
void Expect(const std::vector<std::string>& expected, const std::string& message) { Check(events == expected, message); }
void ReadyRead(int count) { selects.push_back({1}); reads.push_back(count); }
void AppendReadTrace(std::vector<std::string>& out, int wanted, int count, int offset) {
    out.push_back("select:8:0:100000"); out.push_back("recv:" + std::to_string(wanted));
    out.push_back("log:RecieveExactSize:: ------Bytes Read %d Total Recieved %d|" + std::to_string(count) + "|" + std::to_string(offset));
}
void TestSend() {
    CEncryption crypto; CSendSocket socket; socket.m_pEncryptor = &crypto;
    char input[] = "abcde";
    Reset(); writes = {2,1,2}; Check(socket.SendExactSize(input,5,false), "short writes complete");
    Expect({"log:START SendExactSize Total %d|5","send:5","send:3","send:2"}, "short-write offsets and logging");
    Check(std::string(sent.begin(),sent.end()) == "abcde", "short writes preserve every byte");
    for (int terminal : {0, SOCKET_ERROR}) {
        Reset(); writes = {2,terminal}; Check(!socket.SendExactSize(input,5,false), "zero/error write fails");
        Expect({"log:START SendExactSize Total %d|5","send:5","send:3","wsa-error","log:lSize == SOCKET_ERROR, %d|10054"}, "write failure log sequence");
        Check(sent.size() == 2, "write failure does not replay prefix");
    }
    Reset(); Check(socket.SendExactSize(input,0,false), "zero-byte send succeeds"); Expect({"log:START SendExactSize Total %d|0"}, "zero-byte send does not call Winsock");
    Reset(); Check(!socket.SendExactSize(input,-1,false), "negative send preserves false result"); Expect({"log:START SendExactSize Total %d|-1"}, "negative send does not call Winsock");
    Reset(); socket.m_pEncryptor = nullptr; Check(!socket.SendExactSize(input,5,true), "missing encryptor fails");
    Expect({"assert","log:SendExactSize::Encryption not initialized"}, "missing encryptor fails before start"); socket.m_pEncryptor = &crypto;
    Reset(); encryptionOkay = false; Check(!socket.SendExactSize(input,5,true), "encryption failure fails");
    Expect({"log:START SendExactSize Total %d|5","encrypt:5:primary","log:SendExactSize::Failed to encrypt data"}, "encryption failure does not send or free input");
    Reset(); writes = {1,2}; Check(socket.SendExactSize(input,5,true), "encrypted short writes complete");
    Expect({"log:START SendExactSize Total %d|5","encrypt:5:primary","send:3","send:2","free"}, "encrypted buffer freed after send");
    Check(std::string(sent.begin(),sent.end()) == "enc", "encrypt output is sent");
    Reset(); writes = {SOCKET_ERROR}; Check(!socket.SendExactSize(input,5,true), "encrypted send failure");
    Expect({"log:START SendExactSize Total %d|5","encrypt:5:primary","send:3","wsa-error","log:lSize == SOCKET_ERROR, %d|10054","free"}, "encrypted buffer freed on socket failure");
    Reset(); encryptionAlias = true; writes = {5}; Check(socket.SendExactSize(input,5,true), "alias encrypt output sends");
    Expect({"log:START SendExactSize Total %d|5","encrypt:5:primary","send:5"}, "alias output is not freed");
    Reset(); encryptionAlias = true; writes = {424}; CSendInfo data;
    std::memcpy(data.m_cDesc, "wire", 4);
    Check(sizeof(data) == 424, "SendCSendData uses the fixed V2 wire size");
    Check(socket.SendCSendData(data, MyEnums::REQUEST_FILES), "SendCSendData sends encrypted wire object");
    Expect({"log:START SendExactSize Total %d|424","encrypt:424:primary","send:424"}, "SendCSendData delegates size and encryption");
    Check(data.m_Type == MyEnums::REQUEST_FILES && sent.size() == sizeof(data), "SendCSendData updates type before transmission");
    Check(std::memcmp(sent.data(), &data, sizeof(data)) == 0, "SendCSendData sends exact object bytes");
}
void TestRecvTo() {
    char buffer[5] = {};
    Reset(); selects = {{-1}}; Check(recv_to(7,buffer,5,0,100) == -1, "select error maps -1"); Expect({"select:8:0:100000"}, "select error does not receive");
    Reset(); selects = {{0}}; Check(recv_to(7,buffer,5,0,100) == -2, "select timeout maps -2");
    Reset(); selects = {{1,false}}; Check(recv_to(7,buffer,5,0,100) == -2, "unready set maps -2"); Expect({"select:8:0:100000"}, "unready set does not receive");
    Reset(); incoming = {'a','b'}; ReadyRead(2); Check(recv_to(7,buffer,5,0,100) == 2, "recv_to returns short read"); Check(std::string(buffer,buffer+2) == "ab", "recv_to copies received data");
    for (int result : {0, SOCKET_ERROR}) { Reset(); ReadyRead(result); Check(recv_to(7,buffer,5,0,100) == result, "recv_to preserves disconnect/error"); }
}
void TestReceive() {
    CRecieveSocket socket; char buffer[8];
    Reset(); std::memset(buffer,'?',sizeof(buffer)); incoming = {'a','b','c','d','e'}; ReadyRead(2); ReadyRead(3);
    Check(socket.RecieveExactSize(buffer+1,5), "short reads complete");
    std::vector<std::string> expected{"log:RecieveExactSize:: ------ Start wanted size %d|5"}; AppendReadTrace(expected,5,2,2); AppendReadTrace(expected,3,3,5); Expect(expected,"short-read offsets and per-chunk logs");
    Check(std::string(buffer,buffer+8) == "?abcde??", "short reads preserve data and guards");
    Reset(); incoming = {'a','b'}; selects = {{0},{0},{1},{0},{0},{1}}; reads = {1,1};
    Check(socket.RecieveExactSize(buffer,2), "each successful short fragment resets the three-poll budget");
    Expect({"log:RecieveExactSize:: ------ Start wanted size %d|2",
            "select:8:0:100000","select:8:0:100000","select:8:0:100000","recv:2",
            "log:RecieveExactSize:: ------Bytes Read %d Total Recieved %d|1|1",
            "select:8:0:100000","select:8:0:100000","select:8:0:100000","recv:1",
            "log:RecieveExactSize:: ------Bytes Read %d Total Recieved %d|1|2"},
           "timeout budget restarts after a successful fragment rather than accumulating across the transfer");
    Check(std::string(buffer,buffer+2) == "ab" && selects.empty() && reads.empty(), "fragment retry budgets and bytes consumed exactly");
    for (int size : {0,-1}) { Reset(); Check(socket.RecieveExactSize(buffer,size), "nonpositive receive succeeds"); Expect({"log:RecieveExactSize:: ------ Start wanted size %d|"+std::to_string(size)}, "nonpositive receive has no socket calls"); }
    Reset(); ReadyRead(0); Check(!socket.RecieveExactSize(buffer,5), "disconnect fails");
    Expect({"log:RecieveExactSize:: ------ Start wanted size %d|5","select:8:0:100000","recv:5","log:RecieveExactSize:: ********ERROR lRecieveCount == 0"}, "disconnect log differs from error log");
    for (bool selectError : {false,true}) {
        Reset(); if (selectError) selects.push_back({-1}); else ReadyRead(SOCKET_ERROR);
        Check(!socket.RecieveExactSize(buffer,5), "socket/select error fails");
        expected = {"log:RecieveExactSize:: ------ Start wanted size %d|5","select:8:0:100000"}; if (!selectError) expected.push_back("recv:5"); expected.push_back("assert"); expected.push_back("log:RecieveExactSize:: Socket Error"); Expect(expected,"immediate error and assertion sequence");
    }
    Reset(); selects = {{0},{0},{0}}; Check(!socket.RecieveExactSize(buffer,5), "read timeout fails");
    Expect({"log:RecieveExactSize:: ------ Start wanted size %d|5","select:8:0:100000","select:8:0:100000","select:8:0:100000","assert","log:RecieveExactSize:: Timeout waiting for server"}, "timeout uses configured number of 100ms polls");
    Reset(); CGetSetOptions::timeout = 99; Check(!socket.RecieveExactSize(buffer,5), "sub-100ms timeout preserves zero-poll disconnect behavior");
    Expect({"log:RecieveExactSize:: ------ Start wanted size %d|5","log:RecieveExactSize:: ********ERROR lRecieveCount == 0"}, "zero-poll behavior frozen without repair");
    Reset(); CGetSetOptions::timeout = 1800; CFileTransferProgressDlg progress; socket.m_pProgress = &progress;
    for (int i=0;i<17;++i) { selects.push_back({0}); }
    ReadyRead(3); incoming = {'a','b','c'};
    Check(socket.RecieveExactSize(buffer,3), "receive progresses after waiting UI");
    expected = {"log:RecieveExactSize:: ------ Start wanted size %d|3"}; for (int i=0;i<17;++i) expected.push_back("select:8:0:100000");
    expected.insert(expected.end(),{"progress:get","progress:set:Requesting data from Server","progress:pump","progress:cancel?","select:8:0:100000","recv:3","progress:set:before","log:RecieveExactSize:: ------Bytes Read %d Total Recieved %d|3|3"}); Expect(expected,"progress starts on seventeenth timeout and restores text before bytes log");
    Reset(); CGetSetOptions::timeout = 1800; progress = CFileTransferProgressDlg{}; progress.cancel = true;
    for (int i=0;i<17;++i) { selects.push_back({0}); }
    Check(!socket.RecieveExactSize(buffer,3), "cancelled wait fails");
    expected = {"log:RecieveExactSize:: ------ Start wanted size %d|3"}; for (int i=0;i<17;++i) expected.push_back("select:8:0:100000");
    expected.insert(expected.end(),{"progress:get","progress:set:Requesting data from Server","progress:pump","progress:cancel?"}); Expect(expected,"cancel returns without another receive or text restore");
    Check(progress.text.value == "Requesting data from Server", "cancel preserves existing message state");
}
template<class Packet> std::vector<UCHAR> PacketBytes(const Packet& packet) {
    const auto* first = reinterpret_cast<const UCHAR*>(&packet); return std::vector<UCHAR>(first,first+sizeof(packet));
}
void TestPasswords() {
    CEncryption crypto; CRecieveSocket socket; socket.m_pEncryptor = &crypto; char input[] = "enc"; long out = 99;
    Reset(); CGetSetOptions::m_csNetworkPasswordArray.values = {"backup0","backup1"}; theApp.m_lLastGoodIndexForNextworkPassword = 1;
    decryptSteps = {{false,{}},{true,{'o','k'}}}; Check(socket.DecryptWithConfiguredPasswords(input,3,out), "fallback password succeeds");
    Expect({"decrypt:3:backup1","log:ReceiveEncryptedData:: Failed to Decrypt data password = %s|primary","decrypt:3:primary"}, "cached password tried first and failure log retains primary text");
    Check(theApp.m_lLastGoodIndexForNextworkPassword == -1 && out == 2, "successful password cached and length set"); socket.FreeDecryptedData();
    Reset(); CGetSetOptions::m_csNetworkPasswordArray.values = {"backup0","backup1"}; theApp.m_lLastGoodIndexForNextworkPassword = -1;
    decryptSteps = {{false,{}},{false,{}},{false,{}},{false,{}}}; Check(!socket.DecryptWithConfiguredPasswords(input,3,out), "all wrong passwords fail");
    Expect({"decrypt:3:primary","log:ReceiveEncryptedData:: Failed to Decrypt data password = %s|primary","decrypt:3:primary","log:ReceiveEncryptedData:: Failed to Decrypt data password = %s|primary","decrypt:3:backup0","log:ReceiveEncryptedData:: Failed to Decrypt data password = %s|primary","decrypt:3:backup1","log:ReceiveEncryptedData:: Failed to Decrypt data password = %s|primary"}, "cached primary retry and configured order preserved"); Check(out == 0, "failure clears returned length");
    Reset(); socket.m_pEncryptor = nullptr; Check(!socket.DecryptWithConfiguredPasswords(input,3,out), "missing decryptor fails"); Expect({"log:DecryptWithConfiguredPasswords::Encryption not initialized"},"missing decryptor logs only"); socket.m_pEncryptor = &crypto;
    Reset(); socket.m_pDataReturnedFromDecrypt = new UCHAR[1]; decryptSteps = {{true,{'n'}}}; Check(socket.DecryptWithConfiguredPasswords(input,3,out), "old decrypted data replaced"); Expect({"free","decrypt:3:primary"},"old output freed before retry"); socket.FreeDecryptedData();
    Reset(); CGetSetOptions::m_csPassword = ""; socket.m_pDataReturnedFromDecrypt = new UCHAR[1]; socket.FreeDecryptedData(); Check(!socket.m_pDataReturnedFromDecrypt,"empty-password delete branch clears pointer"); Expect({},"empty-password output released without encryption FreeBuffer");
}
void TestHandshake() {
    CEncryption crypto; CRecieveSocket socket; socket.m_pEncryptor = &crypto; CSendInfo info;
    Reset(); Check(!socket.RecieveCSendInfo(nullptr), "null output rejected"); Expect({},"null output has no receive");
    Reset(); incoming.assign(572,'x'); ReadyRead(508); decryptSteps = {{true,PacketBytes(CSendInfoV1{})}};
    Check(socket.RecieveCSendInfo(&info), "V1 accepted in first encrypted-size read");
    std::vector<std::string> expected{"log:RecieveExactSize:: ------ Start wanted size %d|508"}; AppendReadTrace(expected,508,508,508); expected.insert(expected.end(),{"decrypt:508:primary","free"}); Expect(expected,"V1 does not query or consume V2 tail"); Check(info.m_nVersion == 1 && info.m_sha256[0] == 0 && inputOffset == 508,"V1 version, empty SHA and unread tail");
    Reset(); incoming.assign(572,'x'); ReadyRead(508); ReadyRead(64); decryptSteps = {{false,{}},{true,PacketBytes(CSendInfo{})}}; pendingBytes = 64;
    Check(socket.RecieveCSendInfo(&info), "V2 accepted after tail read and second decrypt");
    expected = {"log:RecieveExactSize:: ------ Start wanted size %d|508"}; AppendReadTrace(expected,508,508,508); expected.insert(expected.end(),{"decrypt:508:primary","log:ReceiveEncryptedData:: Failed to Decrypt data password = %s|primary","log:RecieveExactSize:: ------ Start wanted size %d|64"}); AppendReadTrace(expected,64,64,64); expected.insert(expected.end(),{"decrypt:572:primary","free"}); Expect(expected,"V2 retry and buffer-release ordering"); Check(info.m_nVersion == 2 && inputOffset == 572,"V2 frame consumed once");
    for (u_long pending : {u_long{0},u_long{63}}) {
        Reset(); incoming.assign(572,'x'); ReadyRead(508);
        if (pending == 0) { selects.push_back({0}); ReadyRead(64); }
        else { ReadyRead(63); selects.push_back({0}); ReadyRead(1); }
        decryptSteps = {{false,{}},{true,PacketBytes(CSendInfo{})}}; pendingBytes = pending;
        Check(socket.RecieveCSendInfo(&info), "fragmented V2 awaits delayed tail");
        Check(info.m_nVersion == 2 && inputOffset == 572 && selects.empty() && reads.empty() && decryptSteps.empty(), "fragmented frame fully consumed");
        Check(std::find(events.begin(),events.end(),"pending") == events.end(), "TCP byte availability does not choose frame length");
    }
    Reset(); incoming.assign(508,'x'); ReadyRead(508); selects.insert(selects.end(), {{0},{0},{0}}); decryptSteps = {{false,{}}};
    Check(!socket.RecieveCSendInfo(&info), "wrong-password V1/incomplete V2 fails after configured timeout");
    Check(inputOffset == 508 && selects.empty() && decryptSteps.empty() && events.back() == "log:RecieveExactSize:: Timeout waiting for server", "bounded tail wait performs no second decrypt");
    Reset(); incoming.assign(508,'x'); ReadyRead(508); ReadyRead(0); decryptSteps = {{false,{}}}; pendingBytes = 64; Check(!socket.RecieveCSendInfo(&info),"V2 tail disconnect fails"); Check(decryptSteps.empty() && inputOffset == 508,"tail disconnect prevents second decrypt"); Check(events.back() == "log:RecieveExactSize:: ********ERROR lRecieveCount == 0","tail disconnect retains receive error");
    Reset(); incoming.assign(572,'x'); ReadyRead(508); ReadyRead(64); decryptSteps = {{false,{}},{false,{}}}; pendingBytes = 64; Check(!socket.RecieveCSendInfo(&info),"second decrypt failure fails"); Check(inputOffset == 572 && decryptSteps.empty() && std::find(events.begin(),events.end(),"free") == events.end(),"failed decrypt allocates no accepted output");
    Reset(); ReadyRead(0); Check(!socket.RecieveCSendInfo(&info),"prefix disconnect fails"); Check(std::find(events.begin(),events.end(),"pending") == events.end(),"prefix failure does not query tail");
    Reset(); incoming.assign(508,'x'); ReadyRead(508); CSendInfo invalid; invalid.m_nSize = 123; decryptSteps = {{true,PacketBytes(invalid)}}; Check(!socket.RecieveCSendInfo(&info),"decrypted invalid layout rejected"); Check(events.back() == "free" && std::find(events.begin(),events.end(),"pending") == events.end(),"successful decrypt rejected by parser is freed without V2 retry");
}
void TestHostLoopback() {
#if defined(__unix__)
    Reset();
    const int listener = ::socket(AF_INET, SOCK_STREAM, 0);
    Check(listener >= 0, "host loopback listener");
    sockaddr_in address{}; address.sin_family = AF_INET; address.sin_addr.s_addr = htonl(INADDR_LOOPBACK); address.sin_port = 0;
    Check(::bind(listener, reinterpret_cast<sockaddr*>(&address), sizeof(address)) == 0, "bind host loopback");
    socklen_t addressSize = sizeof(address);
    Check(::getsockname(listener, reinterpret_cast<sockaddr*>(&address), &addressSize) == 0, "host loopback assigned port");
    Check(::listen(listener, 1) == 0, "listen host loopback");
    const int client = ::socket(AF_INET, SOCK_STREAM, 0); Check(client >= 0, "host loopback client");
    Check(::connect(client, reinterpret_cast<sockaddr*>(&address), sizeof(address)) == 0, "connect host loopback");
    const int peer = ::accept(listener, nullptr, nullptr); Check(peer >= 0, "accept host loopback");
    ::close(listener);
    hostLoopback = true;
    CSendSocket sender; sender.m_Connection = client;
    CRecieveSocket receiver; receiver.m_Sock = peer;
    char input[] = "abcde", output[5] = {};
    Check(sender.SendExactSize(input, 5, false), "production sender over local TCP with 2-byte adapter writes");
    Check(receiver.RecieveExactSize(output, 5), "production receiver over local TCP with 2-byte adapter reads");
    Check(std::memcmp(input, output, 5) == 0, "local TCP payload byte equality");
    Check(std::count(events.begin(), events.end(), "host-send:5") == 1 && std::count(events.begin(), events.end(), "host-send:3") == 1 && std::count(events.begin(), events.end(), "host-send:1") == 1, "local TCP short-write offsets");
    Check(::shutdown(client, SHUT_WR) == 0, "host peer shutdown");
    Check(!receiver.RecieveExactSize(output, 1), "host TCP shutdown maps to disconnect failure");
    Check(events.back() == "log:RecieveExactSize:: ********ERROR lRecieveCount == 0", "host TCP disconnect log");
    ::close(client); ::close(peer); hostLoopback = false;
    std::cout << "WP7 host TCP loopback passed (2-byte adapters; not Winsock/peer/file integration)\n";
#endif
}
} // namespace WP7Socket
void RunNetworkSocketTests() {
    WP7Socket::TestSend(); WP7Socket::TestRecvTo(); WP7Socket::TestReceive(); WP7Socket::TestPasswords(); WP7Socket::TestHandshake(); WP7Socket::TestHostLoopback();
    std::cout << "WP7 production socket orchestration checks passed (Winsock/Crypto/UI boundaries stubbed)\n";
}
#ifndef WP7_SOCKET_NO_MAIN
int main() { RunNetworkSocketTests(); }
#endif
'''


def build_program(source_root):
    """Return one TU; exported RunNetworkSocketTests also supports combined linking."""
    source_root = Path(source_root)
    header = (source_root / "src/ServerDefines.h").read_text()
    receive = (source_root / "src/RecieveSocket.cpp").read_text()
    send = (source_root / "src/SendSocket.cpp").read_text()
    wire = "\n".join(braced_item(header, r"class\s+" + name + r"\s*\{") + ";" for name in ("MyEnums", "CSendInfo", "CSendInfoV1"))
    wire = re.sub(r"\blong\b", "std::int32_t", wire)
    size_macro = re.search(r"#define ENCRYPTED_SIZE_CSENDINFO[^\n]*", receive)
    size_constant = re.search(r"static const int kEncryptedSizeV2\s*=[\s\S]*?;", receive)
    if not size_macro or not size_constant:
        raise ValueError("encrypted-size constants missing")
    functions = [definition(send, "CSendSocket::SendExactSize"), definition(send, "CSendSocket::SendCSendData")]
    for name in ("CRecieveSocket::FreeDecryptedData", "CRecieveSocket::DecryptWithConfiguredPasswords", "recv_to", "CRecieveSocket::RecieveExactSize"):
        function = definition(receive, name)
        if name in ("recv_to", "CRecieveSocket::RecieveExactSize"):
            # Only the unchanged functions' existing iof/readset/res locals are unused.
            # Keep every other function and all new test code under full -Werror.
            function = ('#if defined(__GNUC__)\n#pragma GCC diagnostic push\n'
                        '#pragma GCC diagnostic ignored "-Wunused-variable"\n#endif\n'
                        + function + '\n#if defined(__GNUC__)\n#pragma GCC diagnostic pop\n#endif\n')
        functions.append(function)
    functions += [size_macro.group(), size_constant.group(), definition(receive, "AcceptSendInfo"), definition(receive, "CRecieveSocket::RecieveCSendInfo")]
    return PRELUDE.replace("@WIRE@", wire) + "\n".join(functions) + TESTS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--compiler", default="g++")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="ditto-wp7-socket-") as temp:
        source = Path(temp) / "socket.cpp"
        binary = Path(temp) / "socket"
        source.write_text(build_program(args.source_root))
        subprocess.run([args.compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-pedantic", str(source), "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    main()
