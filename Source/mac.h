// Minimal 64-bit declarations for the public selectors used by desktop.m.
#define nil ((id)0)
#define NO 0
#define YES 1
#ifdef __arm64__
typedef _Bool BOOL;
#else
typedef signed char BOOL;
#endif
typedef unsigned long U;
typedef struct {double width,height;} NSSize;
typedef struct {struct {double x,y;} origin; NSSize size;} NSRect;
typedef struct {U location,length;} NSRange;
@class NSURL,NSString,NSData,NSMenuItem,NSException,NSNotification;
@protocol WKScriptMessageHandler @end
@protocol NSApplicationDelegate @end
@protocol NSWindowDelegate @end
__attribute__((objc_root_class))
@interface NSObject { Class isa; }
-(BOOL)isEqual:(id)o;+(id)alloc;+(Class)class;-(id)init;-(id)retain;-(BOOL)isKindOfClass:(Class)c;
@end
@interface NSException:NSObject @end
@interface NSString:NSObject
+(id)stringWithFormat:(NSString*)s,...;
-(const char*)UTF8String;-(U)length;-(id)stringByAppendingString:(id)s;-(id)dataUsingEncoding:(U)e;
@end
@interface NSArray:NSObject
+(id)arrayWithObject:(id)o;
@end
@interface NSMenu:NSObject
-(id)initWithTitle:(id)t;-(NSMenuItem*)addItemWithTitle:(id)t action:(SEL)a keyEquivalent:(id)k;
@end
@interface NSMenuItem:NSObject
-(void)setSubmenu:(id)m;
@end
@interface NSApplication:NSObject
+(id)sharedApplication;-(void)setMainMenu:(id)m;-(BOOL)activateIgnoringOtherApps:(BOOL)b;
-(BOOL)setActivationPolicy:(long)p;-(void)setDelegate:(id)d;-(void)run;
-(void)terminate:(id)sender;
@end
@interface NSScreen:NSObject
+(NSScreen*)mainScreen;-(NSRect)visibleFrame;
@end
@interface NSWindow:NSObject
-(id)initWithContentRect:(NSRect)b styleMask:(U)m backing:(U)p defer:(BOOL)d;
-(void)setTitle:(id)t;-(void)setContentMinSize:(NSSize)s;-(void)setReleasedWhenClosed:(BOOL)b;
-(void)setDelegate:(id)o;-(void)setContentView:(id)v;-(void)center;-(void)makeKeyAndOrderFront:(id)s;
@end
@interface WKUserContentController:NSObject
-(void)addScriptMessageHandler:(id)o name:(id)n;
@end
@interface WKWebViewConfiguration:NSObject
-(WKUserContentController*)userContentController;
@end
@interface WKWebView:NSObject
-(NSURL*)URL;-(id)initWithFrame:(NSRect)r configuration:(id)c;-(void)setAutoresizingMask:(U)m;
-(id)loadFileURL:(id)u allowingReadAccessToURL:(id)a;-(id)evaluateJavaScript:(id)s completionHandler:(id)b;
@end
@interface WKFrameInfo:NSObject
-(BOOL)isMainFrame;
@end
@interface WKScriptMessage:NSObject
-(WKFrameInfo*)frameInfo;-(id)body;
@end
@interface NSURL:NSObject
-(BOOL)isFileURL;
-(NSURL*)URLByAppendingPathComponent:(id)p;-(NSString*)path;
@end
@interface NSBundle:NSObject
+(NSBundle*)mainBundle;-(NSURL*)resourceURL;
@end
@interface NSTask:NSObject
-(void)setLaunchPath:(id)p;-(void)setArguments:(id)a;-(void)setStandardInput:(id)h;
-(void)setStandardOutput:(id)h;-(void)launch;-(BOOL)isRunning;
@end
@interface NSFileHandle:NSObject
-(int)fileDescriptor;-(void)writeData:(id)d;-(void)closeFile;
@end
@interface NSPipe:NSObject
+(id)pipe;-(id)fileHandleForWriting;-(id)fileHandleForReading;
@end
@interface NSData:NSObject
+(id)dataWithBytes:(const void*)p length:(U)n;-(id)base64EncodedStringWithOptions:(U)n;
-(const void*)bytes;-(U)length;
@end
@interface NSMutableData:NSData
-(void)appendBytes:(const void*)p length:(U)n;
-(void)replaceBytesInRange:(NSRange)r withBytes:(const void*)p length:(U)n;
@end
@interface NSTimer:NSObject
+(id)scheduledTimerWithTimeInterval:(double)t target:(id)o selector:(SEL)s userInfo:(id)i repeats:(BOOL)b;
-(void)invalidate;
@end
