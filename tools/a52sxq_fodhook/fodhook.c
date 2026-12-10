/* a52sxq: tag the optical FOD spot plane (421,2018 238x238 on CRTC 106) with
 * FOD_PRESSED_LAYER_ZORDER while the panel finger mask is on, so the kernel takes
 * its native FOD path (dim layer + CSC bypass), as LineageOS SurfaceFlinger does. */
typedef unsigned int u32; typedef unsigned long long u64; typedef unsigned long uptr;
struct atomic_req {u32 flags,n;u64 objs,counts,props,values,reserved,user;};
struct plane {u64 fb,crtc,x,y,w,h,z;};
struct state {u32 initialized,applied;struct plane p[8];};
extern __attribute__((visibility("hidden"))) struct state fod_state;
extern __attribute__((visibility("hidden"))) int real_drmIoctl(int,unsigned long,void*);
#define FODBIT 0x20000000ULL
#define NPL 8
#define MAXP 1024
static const u32 ids[NPL]={60,81,87,90,93,97,100,103};
static long sys3(long nr,long a,long b,long c){register long x8 __asm__("x8")=nr;register long x0 __asm__("x0")=a;register long x1 __asm__("x1")=b;register long x2 __asm__("x2")=c;__asm__ volatile("svc 0":"+r"(x0):"r"(x8),"r"(x1),"r"(x2):"memory","cc");return x0;}
static int mask_on(void){static const char path[]="/sys/class/lcd/panel/actual_mask_brightness";long fd=sys3(56,-100,(long)path,0);if(fd<0)return 0;char b[4]={0};long n=sys3(63,fd,(long)b,4);sys3(57,fd,0,0);return n>0&&b[0]>'0'&&b[0]<='9';}
static void upd(struct plane *p,u32 prop,u64 v){switch(prop){case 13:p->x=v;break;case 14:p->y=v;break;case 15:p->w=v;break;case 16:p->h=v;break;case 17:p->fb=v;break;case 20:p->crtc=v;break;case 61:p->z=v&~FODBIT;break;}}
static int slot(u32 id){for(int k=0;k<NPL;k++)if(ids[k]==id)return k;return -1;}
int fod_bridge_ioctl(int fd,unsigned long req,void *arg){
 if(req!=0xc03864bcUL||!arg)return real_drmIoctl(fd,req,arg);
 struct atomic_req *src=arg,copy=*src;struct state *s=&fod_state;
 if(src->n>56)return real_drmIoctl(fd,req,arg);
 u32 *so=(u32*)(uptr)src->objs,*sc=(u32*)(uptr)src->counts,*sp=(u32*)(uptr)src->props;u64 *sv=(u64*)(uptr)src->values;
 u32 total=0;for(u32 i=0;i<src->n;i++){total+=sc[i];if(total>MAXP-NPL)return real_drmIoctl(fd,req,arg);}
 struct plane nw[NPL];for(int k=0;k<NPL;k++)nw[k]=s->p[k];
 u32 in=0;for(u32 i=0;i<src->n;i++){int k=slot(so[i]);for(u32 j=0;j<sc[i];j++,in++)if(k>=0)upd(&nw[k],sp[in],sv[in]);}
 int target=-1,cand=0;for(int k=0;k<NPL;k++){struct plane *p=&nw[k];if(p->fb&&p->crtc==106&&p->x==421&&p->y==2018&&p->w==238&&p->h==238){target=k;cand++;}}
 u32 want=0;if(cand==1&&mask_on())want=1u<<target;
 u32 touch=want|s->applied;
 int r;
 if(!touch){r=real_drmIoctl(fd,req,arg);goto done;}
 u32 objs[64],counts[64],props[MAXP];u64 values[MAXP];u32 out=0,seen=0;in=0;
 for(u32 i=0;i<src->n;i++){objs[i]=so[i];counts[i]=sc[i];int k=slot(so[i]);if(k>=0&&!(touch&(1u<<k)))k=-1;int found=0;
  for(u32 j=0;j<sc[i];j++,in++,out++){props[out]=sp[in];values[out]=sv[in];if(k>=0&&sp[in]==61){values[out]=nw[k].z|((want>>k)&1?FODBIT:0);found=1;}}
  if(k>=0){seen|=1u<<k;if(!found){props[out]=61;values[out++]=nw[k].z|((want>>k)&1?FODBIT:0);counts[i]++;}}}
 for(int k=0;k<NPL;k++)if((touch&~seen)&(1u<<k)){objs[copy.n]=ids[k];counts[copy.n++]=1;props[out]=61;values[out++]=nw[k].z|((want>>k)&1?FODBIT:0);}
 copy.objs=(uptr)objs;copy.counts=(uptr)counts;copy.props=(uptr)props;copy.values=(uptr)values;
 r=real_drmIoctl(fd,req,&copy);
 done:
 if(!r&&!(src->flags&0x100)){for(int k=0;k<NPL;k++)s->p[k]=nw[k];s->applied=want;}
 return r;}
