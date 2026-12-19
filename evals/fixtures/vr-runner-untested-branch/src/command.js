// The shell command that runs a contract script on the host platform.

export function platformCommand(platform, script) {
  if (platform === 'win32') {
    return ['cmd.exe', '/d', '/s', '/c', script];
  }
  return ['/bin/sh', '-c', script];
}
