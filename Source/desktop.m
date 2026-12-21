// AppHarvest's desktop host uses only AppKit, Foundation and WebKit.
// Compiles against Apple's SDK on Mac or the small ABI declarations for cross builds.
#ifdef APPHARVEST_CROSS
#import "mac.h"
#else
#import <AppKit/AppKit.h>
#import <WebKit/WebKit.h>
#endif
#include <unistd.h>
#include <fcntl.h>
#include <string.h>
#include <signal.h>
#include <errno.h>

@interface HarvestHost : NSObject <WKScriptMessageHandler,NSApplicationDelegate,NSWindowDelegate> {
    WKWebView *web;
    NSWindow *window;
    NSTask *engine;
    NSFileHandle *input,*output;
    NSMutableData *pending;
    BOOL ready, dead;
}
@end

@implementation HarvestHost
- (void)applicationDidFinishLaunching:(NSNotification *)note {
    NSMenu *main = [[NSMenu alloc] initWithTitle:@""];
    NSMenuItem *item = [main addItemWithTitle:@"AppHarvest" action:NULL keyEquivalent:@""];
    NSMenu *app = [[NSMenu alloc] initWithTitle:@"AppHarvest"];
    [app addItemWithTitle:@"About AppHarvest" action:@selector(orderFrontStandardAboutPanel:) keyEquivalent:@""];
    [app addItemWithTitle:@"Hide AppHarvest" action:@selector(hide:) keyEquivalent:@"h"];
    [app addItemWithTitle:@"Quit AppHarvest" action:@selector(terminate:) keyEquivalent:@"q"];
    [item setSubmenu:app];
    NSMenu *edit = [[NSMenu alloc] initWithTitle:@"Edit"];
    [[main addItemWithTitle:@"Edit" action:NULL keyEquivalent:@""] setSubmenu:edit];
    [edit addItemWithTitle:@"Undo" action:@selector(undo:) keyEquivalent:@"z"];
    [edit addItemWithTitle:@"Cut" action:@selector(cut:) keyEquivalent:@"x"];
    [edit addItemWithTitle:@"Copy" action:@selector(copy:) keyEquivalent:@"c"];
    [edit addItemWithTitle:@"Paste" action:@selector(paste:) keyEquivalent:@"v"];
    [edit addItemWithTitle:@"Select All" action:@selector(selectAll:) keyEquivalent:@"a"];
    NSMenu *wm = [[NSMenu alloc] initWithTitle:@"Window"];
    [[main addItemWithTitle:@"Window" action:NULL keyEquivalent:@""] setSubmenu:wm];
    [wm addItemWithTitle:@"Minimise" action:@selector(performMiniaturize:) keyEquivalent:@"m"];
    [wm addItemWithTitle:@"Zoom" action:@selector(performZoom:) keyEquivalent:@""];
    [wm addItemWithTitle:@"Close" action:@selector(performClose:) keyEquivalent:@"w"];
    [[NSApplication sharedApplication] setMainMenu:main];
    NSRect screen = [[NSScreen mainScreen] visibleFrame];
    double w=screen.size.width-32, h=screen.size.height-60;
    NSRect bounds={{0,0},{w>1210?1210:w,h>818?818:h}};
    window=[[NSWindow alloc] initWithContentRect:bounds styleMask:15 backing:2 defer:NO];
    [window setTitle:@"AppHarvest"];
    [window setContentMinSize:(NSSize){905,590}];
    [window setReleasedWhenClosed:NO];
    [window setDelegate:self];
    WKWebViewConfiguration *config=[[WKWebViewConfiguration alloc] init];
    [[config userContentController] addScriptMessageHandler:self name:@"harvest"];
    web=[[WKWebView alloc] initWithFrame:bounds configuration:config];
    [web setAutoresizingMask:18];
    [window setContentView:web];
    [window center];
    [window makeKeyAndOrderFront:nil];
    [[NSApplication sharedApplication] activateIgnoringOtherApps:YES];
    NSURL *base = [[NSBundle mainBundle] resourceURL];
    [web loadFileURL:[base URLByAppendingPathComponent:@"index.html"] allowingReadAccessToURL:base];
    engine=[[NSTask alloc] init];
    [engine setLaunchPath:@"/bin/bash"];
    [engine setArguments:[NSArray arrayWithObject:[[base URLByAppendingPathComponent:@"start.sh"] path]]];
    NSPipe *a=[NSPipe pipe], *b=[NSPipe pipe];
    [engine setStandardInput:a];
    [engine setStandardOutput:b];
    input=[[a fileHandleForWriting] retain];
    output=[[b fileHandleForReading] retain];
    pending=[[NSMutableData alloc] init];
    [engine launch];
    int fd=[output fileDescriptor];
    fcntl(fd,F_SETFL,fcntl(fd,F_GETFL)|O_NONBLOCK);
    [NSTimer scheduledTimerWithTimeInterval:0.15 target:self selector:@selector(drain:) userInfo:nil repeats:YES];
}
- (void)userContentController:(WKUserContentController *)c didReceiveScriptMessage:(WKScriptMessage *)message {
    NSURL *home=[[[NSBundle mainBundle] resourceURL] URLByAppendingPathComponent:@"index.html"];
    if (![[web URL] isFileURL] || ![[[web URL] path] isEqual:[home path]]) return;
    if (![message.frameInfo isMainFrame] || ![[message body] isKindOfClass:[NSString class]]) return;
    ready=YES;
    if(dead) return;
    NSString *line=[message body];
    if ([line length]>18000 || ![engine isRunning]) return;
    if ([line isEqual:@"{\"action\":\"quitForUpdate\"}"]) {
        [[NSApplication sharedApplication] terminate:nil];
        return;
    }
    const char *s=[line UTF8String];
    if (strchr(s,'\n') || strlen(s)>52000) return;
    @try { [input writeData:[[line stringByAppendingString:@"\n"] dataUsingEncoding:4]]; }
    @catch (NSException *e) {}
}
- (void)drain:(NSTimer *)timer {
    if(!ready || dead) return;
    char buf[65536]; ssize_t n;
    while ((n=read([output fileDescriptor],buf,sizeof(buf)))>0) {
        [pending appendBytes:buf length:(unsigned long)n];
        const char *start=[pending bytes], *end=start+[pending length], *ptr=start;
        while(ptr<end) {
            const char *nl=memchr(ptr,'\n',end-ptr);
            if (!nl) break;
            if(nl>ptr) {
                NSData *chunk=[NSData dataWithBytes:ptr length:nl-ptr];
                NSString *encoded=[chunk base64EncodedStringWithOptions:0];
                [web evaluateJavaScript:[NSString stringWithFormat:@"window.fromHost('%@')", encoded] completionHandler:nil];
            }
            ptr=nl+1;
        }
        if(ptr!=start) [pending replaceBytesInRange:(NSRange){0,(unsigned long)(ptr-start)} withBytes:NULL length:0];
    }
    if(n==0 || (n<0 && errno!=EAGAIN && errno!=EINTR)){
        dead=YES;
        [timer invalidate];
        [web evaluateJavaScript:@"window.hostEnded()" completionHandler:nil];
    }
}
- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)sender { return YES; }
- (void)applicationWillTerminate:(NSNotification *)note {
    @try { [input closeFile]; } @catch(NSException *e) {}
}
@end

int main(void){
    @autoreleasepool {
        signal(SIGPIPE,SIG_IGN);
        NSApplication *app=[NSApplication sharedApplication];
        [app setActivationPolicy:0];
        HarvestHost *host=[[HarvestHost alloc] init];
        [app setDelegate:host];
        [app run];
    }
    return 0;
}
