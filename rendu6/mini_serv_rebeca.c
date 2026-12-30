#include <sys/select.h>
#include <stddef.h>
#include <arpa/inet.h>
#include <stdlib.h>
#include <strings.h>
#include <unistd.h>
#include <string.h>
#include <stdio.h>

int sockfd;
int max_fd;
int ids[1024];
int next_ids = 0;
char *msg[1024];
char *out[1024];
fd_set afds, wfds, rfds;


int extract_message(char **buf, char **msg)
{
	char	*newbuf;
	int	i;

	*msg = 0;
	if (*buf == 0)
		return (0);
	i = 0;
	while ((*buf)[i])
	{
		if ((*buf)[i] == '\n')
		{
			newbuf = calloc(1, sizeof(*newbuf) * (strlen(*buf + i + 1) + 1));
			if (newbuf == 0)
				return (-1);
			strcpy(newbuf, *buf + i + 1);
			*msg = *buf;
			(*msg)[i + 1] = 0;
			*buf = newbuf;
			return (1);
		}
		i++;
	}
	return (0);
}

char *str_join(char *buf, char *add)
{
	char	*newbuf;
	int		len;

	if (buf == 0)
		len = 0;
	else
		len = strlen(buf);
	newbuf = malloc(sizeof(*newbuf) * (len + strlen(add) + 1));
	if (newbuf == 0)
		return (0);
	newbuf[0] = 0;
	if (buf != 0)
		strcat(newbuf, buf);
	free(buf);
	strcat(newbuf, add);
	return (newbuf);
}
void fatal(){
    write(2,"Fatal error\n", 12);
    exit(1);
}

void broadcast(int author, char *str){
    for (int fd = 0; fd <= max_fd; fd++){
        if(!FD_ISSET(fd, &afds) || fd == sockfd || fd == author)
            continue ;
        out[fd]=str_join(out[fd], str);
        if (!out[fd])
            fatal();
   }
}

void add_client(){

    char text[64];
    int fd = accept(sockfd, NULL, NULL);
    if (fd < 0)
        return ;
    if (fd > max_fd)
        max_fd = fd;

    ids[fd]=next_ids++;
    out[fd]=NULL;
    msg[fd]=NULL;    
    FD_SET(fd, &afds);

    sprintf(text, "server: client %d just arrived\n", ids[fd]);
    broadcast(fd, text);
    
}

void remove_client(int fd){
    char text[64];
    sprintf(text, "server: client %d just left\n", ids[fd]);
    broadcast(fd, text);
    free(msg[fd]);
    free(out[fd]);
    msg[fd]=NULL;
    out[fd]=NULL;
    FD_CLR(fd, &afds);
    FD_CLR(fd, &rfds);
    close(fd);
}


void read_client (int fd){
    char ret;
    char *line;
    char prefix[64];
    char buf[4097];
    int n = recv(fd, buf, 4096, 0);
    if (n <=0)
    {
        remove_client(fd);
        return ;
    }
    buf[n]=0;
    msg[fd]=str_join(msg[fd], buf);
    if (!msg[fd])
        fatal();
    sprintf(prefix,  "client %d: ", ids[fd]);

    while((ret = extract_message(&msg[fd], &line)) == 1){
        broadcast(fd, prefix);
        broadcast(fd, line);
        free(line);
    }
    if (ret == -1)
        fatal();
}

void flush_client(int fd){
    char *rest=NULL;
    int len=strlen(out[fd]);
    int n = send(fd, out[fd], len, MSG_DONTWAIT | MSG_NOSIGNAL);
    if (n < 0)
        return ;
    if (n < len){
        rest = str_join(NULL, out[fd] + n);
        if (!rest)
            fatal();
    }
    free(out[fd]);
    out[fd]=rest;
}

int main(int ac, char **av) {
	
    if (ac != 2)
    {
        write(2,"Wrong number of arguments\n", 26);
        exit(1);
    }
	struct sockaddr_in servaddr;

	sockfd = socket(AF_INET, SOCK_STREAM, 0);
	if (sockfd == -1) 
        fatal();
	bzero(&servaddr, sizeof(servaddr));

	servaddr.sin_family = AF_INET;
	servaddr.sin_addr.s_addr = htonl(2130706433);
	servaddr.sin_port = htons(atoi(av[1]));

	if ((bind(sockfd, (const struct sockaddr *)&servaddr, sizeof(servaddr))) != 0) 
        fatal();
	if (listen(sockfd, 10) != 0)
        fatal();

    FD_ZERO(&afds);
    FD_SET(sockfd, &afds);
    max_fd = sockfd;

    while(1){
        rfds=afds;
        wfds=afds;

        if (select(max_fd + 1, &rfds, &wfds, NULL, NULL) < 0)
            continue;
        for (int fd = 0; fd <= max_fd; fd++){
            if(FD_ISSET(fd, &rfds) && fd == sockfd)
                add_client();
            else if (FD_ISSET(fd, &rfds))
                read_client(fd);
            if (FD_ISSET(fd, &wfds) && out[fd])
                flush_client(fd);
        }

    }



    
}