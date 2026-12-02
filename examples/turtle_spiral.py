# A turtle spiral that slowly rotates: tracer(0) + update() each frame, timed with ontimer
import turtle

PETALS = 36
SPIN_SPEED = 2.0
LINE_LENGTH = 260

screen = turtle.Screen()
screen.setup(900, 900)
screen.bgcolor("black")
screen.tracer(0)
screen.colormode(1.0)
pen = turtle.Turtle()
pen.hideturtle()
pen.pensize(2)
angle = 0.0


def draw_frame():
    """Clear and redraw the flower turned a little further each frame."""
    global angle
    pen.clear()
    for petal in range(PETALS):
        pen.penup(); pen.goto(0, 0); pen.pendown()
        pen.setheading(angle + petal * 360 / PETALS)
        pen.color((petal / PETALS, 0.4, 1 - petal / PETALS))
        pen.forward(LINE_LENGTH)
        pen.circle(40, 180)
    angle += SPIN_SPEED
    screen.update()
    screen.ontimer(draw_frame, 16)


draw_frame()
turtle.done()
