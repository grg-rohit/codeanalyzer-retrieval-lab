using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Threading.Tasks;

namespace CodeAnalyzer.Research.Services.Credentials;

/// <summary>
/// Windows Credential Manager, via CredWrite/CredRead/CredDelete — ported
/// standalone from the product app's own WindowsCredentialStore, and
/// deliberately kept on the exact same "CodeAnalyzer/" target prefix and
/// key names (see CredentialKeys). Unlike research.db (a separate file to
/// avoid schema/migration conflicts across git branches), an OS-level
/// credential entry has no such conflict risk — it's the same real API key
/// either way, so sharing it means you enter a Gemini/OpenRouter/xAI key
/// once and both the product app and this research tool can use it.
/// </summary>
public sealed class WindowsCredentialStore : ICredentialStore
{
    private const string TargetPrefix = "CodeAnalyzer/";
    private const uint CredTypeGeneric = 1;
    private const uint CredPersistLocalMachine = 2;

    public Task SaveAsync(string key, string secret)
    {
        var secretBytes = System.Text.Encoding.Unicode.GetBytes(secret);
        var blobHandle = Marshal.AllocHGlobal(secretBytes.Length);
        try
        {
            Marshal.Copy(secretBytes, 0, blobHandle, secretBytes.Length);

            var credential = new CREDENTIAL
            {
                Type = CredTypeGeneric,
                TargetName = TargetPrefix + key,
                CredentialBlobSize = (uint)secretBytes.Length,
                CredentialBlob = blobHandle,
                Persist = CredPersistLocalMachine,
                UserName = key,
            };

            if (!CredWrite(ref credential, 0))
                throw new Win32Exception(Marshal.GetLastWin32Error(), "Failed to save credential to Windows Credential Manager.");
        }
        finally
        {
            Marshal.FreeHGlobal(blobHandle);
        }

        return Task.CompletedTask;
    }

    public Task<string?> GetAsync(string key)
    {
        if (!CredRead(TargetPrefix + key, CredTypeGeneric, 0, out var credentialPtr))
            return Task.FromResult<string?>(null);

        try
        {
            var credential = Marshal.PtrToStructure<CREDENTIAL>(credentialPtr);
            if (credential.CredentialBlobSize == 0)
                return Task.FromResult<string?>(string.Empty);

            var bytes = new byte[credential.CredentialBlobSize];
            Marshal.Copy(credential.CredentialBlob, bytes, 0, bytes.Length);
            return Task.FromResult<string?>(System.Text.Encoding.Unicode.GetString(bytes));
        }
        finally
        {
            CredFree(credentialPtr);
        }
    }

    public Task DeleteAsync(string key)
    {
        CredDelete(TargetPrefix + key, CredTypeGeneric, 0);
        return Task.CompletedTask;
    }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct CREDENTIAL
    {
        public uint Flags;
        public uint Type;
        [MarshalAs(UnmanagedType.LPWStr)] public string TargetName;
        [MarshalAs(UnmanagedType.LPWStr)] public string? Comment;
        public long LastWritten;
        public uint CredentialBlobSize;
        public IntPtr CredentialBlob;
        public uint Persist;
        public uint AttributeCount;
        public IntPtr Attributes;
        [MarshalAs(UnmanagedType.LPWStr)] public string? TargetAlias;
        [MarshalAs(UnmanagedType.LPWStr)] public string UserName;
    }

    [DllImport("advapi32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern bool CredWrite(ref CREDENTIAL userCredential, uint flags);

    [DllImport("advapi32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern bool CredRead(string target, uint type, int reservedFlag, out IntPtr credentialPtr);

    [DllImport("advapi32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern bool CredDelete(string target, uint type, int flags);

    [DllImport("advapi32.dll", SetLastError = true)]
    private static extern void CredFree(IntPtr cred);
}
