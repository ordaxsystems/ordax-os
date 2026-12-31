/* Shaders that say they are new and use the words of the old OpenGL, as real
 * programs do (Chitubox draws a print's supports so). Windows' drivers take
 * them. It leaves in "Meus Documentos" how many of the two were taken. */
#include <windows.h>
#include <shlobj.h>
#include <GL/gl.h>
#include <stdio.h>

#define FRAGMENT_SHADER 0x8B30
#define VERTEX_SHADER 0x8B31
#define COMPILE_STATUS 0x8B81

static int taken(GLenum kind, const char *source)
{
	GLuint (APIENTRY *create)(GLenum) = (void *)wglGetProcAddress("glCreateShader");
	void (APIENTRY *give)(GLuint, GLsizei, const char *const *, const GLint *) = (void *)wglGetProcAddress("glShaderSource");
	void (APIENTRY *compile)(GLuint) = (void *)wglGetProcAddress("glCompileShader");
	void (APIENTRY *ask)(GLuint, GLenum, GLint *) = (void *)wglGetProcAddress("glGetShaderiv");
	GLint good = 0;
	GLuint shader;

	if (!create || !give || !compile || !ask)
		return 0;
	shader = create(kind);
	give(shader, 1, &source, NULL);
	compile(shader);
	ask(shader, COMPILE_STATUS, &good);
	return good == GL_TRUE;
}

int WINAPI WinMain(HINSTANCE self, HINSTANCE before, LPSTR line, int show)
{
	PIXELFORMATDESCRIPTOR format = { sizeof(format), 1, PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER,
		PFD_TYPE_RGBA, 32 };
	HWND window = CreateWindowA("STATIC", "OpenGL", WS_OVERLAPPEDWINDOW, 0, 0, 200, 200, NULL, NULL, self, NULL);
	HDC screen = GetDC(window);
	char path[MAX_PATH];
	HGLRC context;
	FILE *file;
	int count;

	(void)before, (void)line, (void)show;
	if (!SetPixelFormat(screen, ChoosePixelFormat(screen, &format), &format) ||
	    !(context = wglCreateContext(screen)) || !wglMakeCurrent(screen, context))
		return 3;
	count = taken(FRAGMENT_SHADER, "#version 330\nuniform sampler2D skin; in vec2 at; out vec4 dot;\n"
		"void main() { dot = texture2D(skin, at); }\n");
	count += taken(VERTEX_SHADER, "#version 330\nattribute vec3 place; varying vec2 at;\n"
		"void main() { at = place.xy; gl_Position = gl_ModelViewProjectionMatrix * vec4(place, 1.0); }\n");
	SHGetFolderPathA(NULL, CSIDL_PERSONAL, NULL, 0, path);
	lstrcatA(path, "\\prova.txt");
	if (!(file = fopen(path, "w")))
		return 2;
	fprintf(file, "opengl=%s taken=%d\n", (const char *)glGetString(GL_VERSION), count);
	return fclose(file) ? 2 : 0;
}
