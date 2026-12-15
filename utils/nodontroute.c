/* LD_PRELOAD: ignora SO_DONTROUTE, che impedisce di raggiungere host oltre un gateway.
 *  * Compilare:  gcc -shared -fPIC -O2 -o nodontroute.so nodontroute.c -ldl
 *   * Usare:      LD_PRELOAD=/percorso/nodontroute.so  idss ...                         */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <sys/socket.h>

int setsockopt(int fd, int level, int opt, const void *val, socklen_t len)
{
	    static int (*real)(int, int, int, const void *, socklen_t);
	        if (!real)
			        real = (int (*)(int, int, int, const void *, socklen_t))dlsym(RTLD_NEXT, "setsockopt");
		    if (level == SOL_SOCKET && opt == SO_DONTROUTE)
			            return 0;               /* finge di averlo impostato */
		        return real(fd, level, opt, val, len);
}
