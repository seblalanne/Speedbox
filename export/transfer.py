# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""FTP and SFTP connections, and the folder results are sent to."""
import ftplib
import posixpath
import stat
from contextlib import contextmanager

import paramiko


def ssh_connect(client, host, port, user, passwd):
    """Password only: the keys of the box are root's and are not the caller's to use."""
    client.connect(host, port=port, username=user, password=passwd, look_for_keys=False,
                   allow_agent=False, timeout=10, banner_timeout=10, auth_timeout=10)


class RemoteFolderMissing(Exception):
    """The folder to send to is not there, or cannot be entered."""


def list_sftp_folder(sftp, remote):
    """The names in `remote`, None when the server only refuses to list them."""
    try:
        mode = sftp.stat(remote).st_mode
    except OSError as error:
        raise RemoteFolderMissing from error
    if not stat.S_ISDIR(mode):
        raise RemoteFolderMissing
    try:
        sftp.stat(posixpath.join(remote or '.', '.'))
    except PermissionError as error:
        raise RemoteFolderMissing from error
    except OSError:
        pass  # a server that does not resolve "dir/." has not refused anything
    try:
        return sftp.listdir(remote)
    except OSError:
        return None


def list_ftp_folder(ftp, remote):
    """As `list_sftp_folder`; the current folder is left as it was, for the relative paths."""
    home = ftp.pwd()
    try:
        ftp.cwd(remote)
    except ftplib.error_perm as error:
        raise RemoteFolderMissing from error
    ftp.cwd(home)
    try:
        return ftp.nlst(remote)
    except ftplib.all_errors:
        return None


@contextmanager
def sftp_session(host, port, user, passwd):
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.WarningPolicy())
    try:
        ssh_connect(client, host, port, user, passwd)
        sftp = client.open_sftp()
        try:
            yield sftp
        finally:
            sftp.close()
    finally:
        client.close()


@contextmanager
def ftp_session(host, port, user, passwd, tls):
    ftp = ftplib.FTP_TLS() if tls else ftplib.FTP()
    try:
        ftp.connect(host, port, timeout=10)
        ftp.login(user, passwd)
        if tls:
            ftp.prot_p()
        yield ftp
        ftp.quit()
    finally:
        ftp.close()
