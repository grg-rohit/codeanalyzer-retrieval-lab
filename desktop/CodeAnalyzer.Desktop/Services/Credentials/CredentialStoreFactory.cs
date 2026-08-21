using System.Runtime.InteropServices;

namespace CodeAnalyzer.Desktop.Services.Credentials;

public static class CredentialStoreFactory
{
    public static ICredentialStore Create()
    {
        if (RuntimeInformation.IsOSPlatform(OSPlatform.Windows))
            return new WindowsCredentialStore();
        if (RuntimeInformation.IsOSPlatform(OSPlatform.OSX))
            return new MacOsCredentialStore();
        return new LinuxCredentialStore();
    }
}
