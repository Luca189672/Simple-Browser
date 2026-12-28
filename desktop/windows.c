#define _UNICODE
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shlobj.h>
#include <urlmon.h>
#include <bcrypt.h>
#include <wchar.h>
#include <stdio.h>
#include <strsafe.h>

#define APP L"Simple Browser"
#define JRE L"zulu25.38.201-ca-fx-jre25.0.5.1-win_x64"
#define URL L"https://cdn.azul.com/zulu/bin/" JRE L".zip"
#define SIZE 2048
static const char checksum[]="9d166109c293bc26a8cfd2f9a0d7014c4f70d75ff0da8896c48448a4bbf7e0c9";
static int error(LPCWSTR msg) { MessageBoxW(NULL,msg,APP,MB_ICONERROR|MB_OK);return 1; }
static BOOL verified(LPCWSTR file) {
    HANDLE fd=CreateFileW(file,GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
    if(fd==INVALID_HANDLE_VALUE) return FALSE;
    BCRYPT_ALG_HANDLE alg=NULL;
    BCRYPT_HASH_HANDLE hash=NULL;
    BYTE buf[32768], digest[32];
    char hex[65]={0};
    DWORD n=0;
    BOOL ok=FALSE;
    if(BCryptOpenAlgorithmProvider(&alg,BCRYPT_SHA256_ALGORITHM,NULL,0)<0) goto done;
    if(BCryptCreateHash(alg,&hash,NULL,0,NULL,0,0)<0) goto done;
    for(;;) {
        if(!ReadFile(fd,buf,sizeof(buf),&n,NULL)) goto done;
        if(!n) break;
        if(BCryptHashData(hash,buf,n,0)<0) goto done;
    }
    if(BCryptFinishHash(hash,digest,sizeof(digest),0)<0) goto done;
    for(int i=0;i<32;i++) snprintf(hex+2*i,3,"%02x",(unsigned int)digest[i]);
    ok=strcmp(hex,checksum)==0;
done:
    if(hash) BCryptDestroyHash(hash);
    if(alg) BCryptCloseAlgorithmProvider(alg,0);
    CloseHandle(fd);
    return ok;
}
static BOOL run(LPCWSTR exe,LPWSTR cmd,LPCWSTR dir,BOOL wait) {
    STARTUPINFOW info={0};
    info.cb=sizeof(info);
    PROCESS_INFORMATION process={0};
    if(!CreateProcessW(exe,cmd,NULL,NULL,FALSE,CREATE_NO_WINDOW,NULL,dir,&info,&process)) return FALSE;
    CloseHandle(process.hThread);
    DWORD code=0;
    if(wait) {
        WaitForSingleObject(process.hProcess,INFINITE);
        if(!GetExitCodeProcess(process.hProcess,&code)) code=1;
    }
    CloseHandle(process.hProcess);
    return code==0;
}
int WINAPI wWinMain(HINSTANCE instance,HINSTANCE prev,LPWSTR args,int show) {
    WCHAR dir[SIZE],base[SIZE],java[SIZE],cmd[8192],tar[SIZE],zip[SIZE],temp[SIZE],final[SIZE],sys[SIZE],source[SIZE];
    PWSTR local=NULL;
    SetDllDirectoryW(L"");
    DWORD len=GetModuleFileNameW(NULL,dir,SIZE);
    if(!len || len>=SIZE || !wcsrchr(dir,L'\\')) return error(L"Cannot locate the folder.");
    *wcsrchr(dir,L'\\')=0;
    if(FAILED(StringCchPrintfW(cmd,8192,L"%ls\\simple-browser.jar",dir)) ||
       GetFileAttributesW(cmd)==INVALID_FILE_ATTRIBUTES) return error(L"Extract the complete ZIP first.");
    if(FAILED(SHGetKnownFolderPath(&FOLDERID_LocalAppData,0,NULL,&local))) return error(L"LocalAppData unavailable.");
    HRESULT hr=StringCchPrintfW(base,SIZE,L"%ls\\SimpleBrowser",local);
    CoTaskMemFree(local);
    if(FAILED(hr) || wcslen(base)>SIZE-200) return error(L"Path too long.");
    CreateDirectoryW(base,NULL);
    StringCchPrintfW(final,SIZE,L"%ls\\" JRE,base);
    StringCchPrintfW(java,SIZE,L"%ls\\bin\\javaw.exe",final);
    if(GetFileAttributesW(java)==INVALID_FILE_ATTRIBUTES) {
        if(MessageBoxW(NULL,L"Download the verified Azul Zulu JavaFX runtime (about 103 MB) from cdn.azul.com for this user? This is only needed on first start.",APP,MB_YESNO|MB_ICONQUESTION)!=IDYES) return 0;
        StringCchPrintfW(temp,SIZE,L"%ls\\install-%lu-%llu",base,GetCurrentProcessId(),GetTickCount64());
        if(!CreateDirectoryW(temp,NULL)) return error(L"Cannot prepare the runtime folder.");
        StringCchPrintfW(zip,SIZE,L"%ls\\runtime.zip",temp);
        StringCchPrintfW(source,SIZE,L"%ls\\" JRE,temp);
        if(!GetSystemDirectoryW(sys,SIZE)) return error(L"Cannot locate System32.");
        StringCchPrintfW(tar,SIZE,L"%ls\\tar.exe",sys);
        StringCchPrintfW(cmd,8192,L"\"%ls\" -xf \"%ls\" -C \"%ls\"",tar,zip,temp);
        HWND status=CreateWindowExW(WS_EX_TOPMOST,L"STATIC",L"Simple Browser   •   Loading JavaFX …",
           WS_VISIBLE|WS_POPUP|WS_BORDER|SS_CENTER|SS_CENTERIMAGE,120,120,420,75,NULL,NULL,instance,NULL);
        if(status) UpdateWindow(status);
        BOOL ok=SUCCEEDED(URLDownloadToFileW(NULL,URL,zip,0,NULL)) && verified(zip) &&
                run(tar,cmd,temp,TRUE) && MoveFileW(source,final);
        DeleteFileW(zip);
        RemoveDirectoryW(temp);
        if(status) DestroyWindow(status);
        if(!ok) return error(L"Could not download, verify or unpack the runtime. Check your connection and free space.");
    }
    StringCchPrintfW(cmd,8192,L"\"%ls\" -Xms16m -XX:+UseSerialGC --enable-native-access=javafx.graphics,javafx.web,javafx.media --add-modules javafx.controls,javafx.web -jar \"%ls\\simple-browser.jar\"",java,dir);
    return run(java,cmd,dir,FALSE)?0:error(L"Could not launch Simple Browser.");
}
