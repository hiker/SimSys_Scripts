##############################################################################
# (c) Crown copyright Met Office. All rights reserved.
# For further details please refer to the file COPYRIGHT
# which you should have received as part of this distribution
##############################################################################

"""This file contains the Rsync class for synchronising file trees.
"""

import os
from pathlib import Path
from typing import List, Optional, Union

from .category import Category
from .tool import Tool


class Rsync(Tool):
    '''This is the base class for `rsync`.
    '''

    def __init__(self):
        super().__init__("rsync", "rsync", Category.RSYNC)

    def execute(self, src: Path,
                dst: Path,
                options: Optional[list[str]] = None):
        '''Execute an rsync command from src to dst. It supports
        ~ expansion for src, and makes sure that `src` end with a `/`
        so that rsync does not create a sub-directory.

        :param src: the input path.
        :param dst: destination path.
        :param options: additional options for rsync. Defaults to
            '--times', '--links', '--stats', '-ru'
        '''
        src_str = os.path.expanduser(str(src))
        if not src_str.endswith('/'):
            src_str += '/'

        if not options:
            options = ['--times', '--links', '--stats', '-ru']
        parameters: List[Union[str, Path]] = options + [src_str, dst]
        return self.run(additional_parameters=parameters)
