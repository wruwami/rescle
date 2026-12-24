# -*- coding: utf-8 -*-
import os

try:
	from setuptools import setup, Extension
	from setuptools.command.build_py import build_py
except ImportError:
	from distutils.core import setup, Extension
	from distutils.command.build_py import build_py


class build_py_after_ext(build_py):
	# SWIG generates rescle.py during build_ext, so it has to run before
	# build_py collects the modules; otherwise only _rescle.pyd is installed.
	def run(self):
		if not os.path.exists('rescle.py'):
			# an up-to-date .pyd in build/ would make build_ext skip SWIG.
			self.get_finalized_command('build_ext').force = True
		self.run_command('build_ext')
		build_py.run(self)


setup(
	name='rescle',
	version='1.0',
	description='Rescle(RESource Command Line Editor) is not a resource compiler, but powerful tool for Windows application developers. ',
	author='OKUMURA Yoshio',
	author_email='yoshio.okumura@gmail.com',
	license="new BSD",
	ext_modules = [
		Extension('_rescle', ['rescle.i', 'rescle.cpp'],
			swig_opts=['-c++'],
			library_dirs=[],
			libraries=[],
			extra_compile_args=['/D_UNICODE', '/DUNICODE'],
			extra_link_args=[])
		],
	py_modules=["rescle"],
	cmdclass={'build_py': build_py_after_ext},
	)
